"""HTTP endpoints for authentication, claims, receipts and notifications."""

import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Header,
    HTTPException,
    UploadFile,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.core.config import settings
from app.core.security import create_token, hash_password, verify_password
from app.db.models import Claim, ExpenseLine, User
from app.db.session import get_db
from app.schemas import ClaimCreate, ClaimOut, LoginIn, RegisterIn, TokenOut
from app.services.claims import (
    LIMITS,
    create_claim,
    finance_approve,
    pay,
    transition,
)
from app.services.notifications import background_notification, hub

router = APIRouter()


@router.post("/auth/register", status_code=201)
async def register(
    data: RegisterIn,
    db: AsyncSession = Depends(get_db),
):
    """Create a new employee account."""
    email = data.email.lower()

    existing_user = await db.scalar(
        select(User).where(User.email == email)
    )

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="Email already registered",
        )

    user = User(
        email=email,
        full_name=data.full_name,
        department=data.department,
        password_hash=hash_password(data.password),
        role="employee",
    )

    db.add(user)
    await db.commit()
    await db.refresh(user)

    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
    }


@router.post("/auth/login", response_model=TokenOut)
async def login(
    data: LoginIn,
    db: AsyncSession = Depends(get_db),
):
    """Authenticate user with temporary account lockout."""
    email = data.email.lower()

    user = await db.scalar(
        select(User).where(User.email == email)
    )

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    now = datetime.now(UTC)

    # Check whether the account is locked.
    if user.locked_until is not None:
        locked_until = user.locked_until

        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(
                tzinfo=UTC
            )

        if locked_until > now:
            raise HTTPException(
                status_code=423,
                detail="Account temporarily locked. Try again later.",
            )

        # Lock period expired.
        user.failed_logins = 0
        user.locked_until = None

    # Verify password.
    if not verify_password(
        data.password,
        user.password_hash,
    ):
        user.failed_logins += 1

        if user.failed_logins >= 5:
            user.locked_until = now + timedelta(minutes=15)

        await db.commit()

        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    # Successful login: reset failed attempts.
    user.failed_logins = 0
    user.locked_until = None

    await db.commit()

    token = create_token(user.id, user.role)

    return TokenOut(access_token=token)


@router.post(
    "/claims",
    response_model=ClaimOut,
    status_code=201,
)
async def create(
    data: ClaimCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    """Create a claim for the logged-in employee."""
    try:
        claim = await create_claim(db, user, data)

        await db.commit()
        await db.refresh(claim)

        return claim

    except ValueError as error:
        await db.rollback()
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error


@router.get(
    "/claims",
    response_model=list[ClaimOut],
)
async def list_claims(
    limit: int = 20,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    """List claims. Employees only see their own claims."""
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)

    query = select(Claim).order_by(
        Claim.created_at.desc()
    )

    if user.role == "employee":
        query = query.where(
            Claim.employee_id == user.id
        )

    query = query.limit(safe_limit).offset(safe_offset)

    result = await db.scalars(query)

    return list(result.all())


@router.get(
    "/claims/{claim_id}",
    response_model=ClaimOut,
)
async def get_claim(
    claim_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    """Get one claim, checking employee ownership."""
    claim = await db.get(Claim, claim_id)

    if claim is None:
        raise HTTPException(
            status_code=404,
            detail="Claim not found",
        )

    if (
        user.role == "employee"
        and claim.employee_id != user.id
    ):
        raise HTTPException(
            status_code=403,
            detail="Not your claim",
        )

    return claim


@router.put(
    "/claims/{claim_id}",
    response_model=ClaimOut,
)
async def edit_claim(
    claim_id: str,
    data: ClaimCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    """Replace expense lines while a claim is draft or returned."""
    claim = await db.get(Claim, claim_id)

    if claim is None:
        raise HTTPException(
            status_code=404,
            detail="Claim not found",
        )

    can_edit = (
        claim.employee_id == user.id
        and claim.status in ("draft", "returned")
    )

    if not can_edit:
        raise HTTPException(
            status_code=403,
            detail="Claim cannot be edited",
        )

    try:
        total = Decimal("0.00")
        new_expenses = []

        for expense_data in data.expenses:
            category = expense_data.category
            amount = expense_data.amount

            if category not in LIMITS:
                raise ValueError("Unknown expense category")

            if amount > LIMITS[category]:
                raise ValueError(
                    f"{category} limit exceeded"
                )

            total += amount

            new_expenses.append(
                ExpenseLine(**expense_data.model_dump())
            )

        claim.expenses.clear()
        claim.expenses.extend(new_expenses)
        claim.total_amount = total

        await db.commit()
        await db.refresh(claim)

        return claim

    except ValueError as error:
        await db.rollback()
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error


@router.post("/claims/{claim_id}/receipt")
async def upload_receipt(
    claim_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    """Validate and save a receipt using its SHA-256 hash as its filename."""
    claim = await db.get(Claim, claim_id)

    if claim is None:
        raise HTTPException(
            status_code=404,
            detail="Claim not found",
        )

    if (
        user.role == "employee"
        and claim.employee_id != user.id
    ):
        raise HTTPException(
            status_code=403,
            detail="Not your claim",
        )

    allowed_types = {
        "image/jpeg",
        "image/png",
        "application/pdf",
    }

    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=415,
            detail="JPEG, PNG or PDF only",
        )

    file_data = await file.read(
        settings.MAX_UPLOAD_BYTES + 1
    )

    if len(file_data) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="File too large",
        )

    file_hash = hashlib.sha256(file_data).hexdigest()

    upload_folder = Path(settings.UPLOAD_DIR)
    upload_folder.mkdir(
        parents=True,
        exist_ok=True,
    )

    (upload_folder / file_hash).write_bytes(file_data)

    return {
        "sha256": file_hash,
        "size": len(file_data),
        "stored_name": file_hash,
    }


@router.post(
    "/claims/{claim_id}/{action}",
    response_model=ClaimOut,
)
async def claim_action(
    claim_id: str,
    action: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
    ),
):
    """Run a claim workflow action after checking the user's role."""
    claim = await db.get(Claim, claim_id)

    if claim is None:
        raise HTTPException(
            status_code=404,
            detail="Claim not found",
        )

    try:
        if action == "submit":
            if (
                user.role != "employee"
                or claim.employee_id != user.id
            ):
                raise HTTPException(
                    status_code=403,
                    detail="Employee can submit own claim",
                )

            await transition(db, claim, action)

        elif action in ("approve", "return", "reject"):
            if user.role != "manager":
                raise HTTPException(
                    status_code=403,
                    detail="Manager role required",
                )

            await transition(db, claim, action)

        elif action == "finance-approve":
            if user.role != "finance":
                raise HTTPException(
                    status_code=403,
                    detail="Finance role required",
                )

            await finance_approve(db, claim)

        elif action == "pay":
            if not idempotency_key:
                raise HTTPException(
                    status_code=400,
                    detail="Idempotency-Key header required",
                )

            await pay(
                db,
                claim,
                user,
                idempotency_key,
            )

        else:
            raise HTTPException(
                status_code=404,
                detail="Unknown action",
            )

        await db.commit()
        await db.refresh(claim)

        background_tasks.add_task(
            background_notification,
            str(claim.id),
            str(claim.employee_id),
            str(claim.status),
        )

        return claim

    except PermissionError as error:
        await db.rollback()
        raise HTTPException(
            status_code=403,
            detail=str(error),
        ) from error

    except ValueError as error:
        await db.rollback()
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error


@router.get("/notifications/stream")
async def notifications(
    user: User = Depends(current_user),
):
    """Stream notifications for the logged-in user using Server-Sent Events."""

    async def event_stream():
        async for message in hub.subscribe(str(user.id)):
            yield f"data: {message}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
    )