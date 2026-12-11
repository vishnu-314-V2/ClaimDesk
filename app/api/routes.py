"""HTTP endpoints for authentication, claims, receipts and notifications."""

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    UploadFile,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.core.config import settings
from app.core.security import (
    create_token,
    hash_password,
    verify_password,
)
from app.db.models import Claim, User
from app.db.session import get_db
from app.schemas import (
    ClaimCreate,
    ClaimOut,
    LoginIn,
    RegisterIn,
    TokenOut,
)
from app.services.claims import (
    create_claim,
    finance_approve,
    pay,
    replace_claim_expenses,
    transition,
)
from app.services.notifications import hub


router = APIRouter()


def is_duplicate_receipt_error(error: IntegrityError) -> bool:
    """Identify a violation of the global receipt-hash constraint."""

    current = error.orig

    while current is not None:
        if (
            getattr(current, "constraint_name", None)
            == "uq_claim_receipts_receipt_hash"
        ):
            return True

        current = (
            getattr(current, "__cause__", None)
            or getattr(current, "__context__", None)
        )

    return False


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

    if user.locked_until is not None:
        locked_until = user.locked_until

        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=UTC)

        if locked_until > now:
            raise HTTPException(
                status_code=423,
                detail="Account temporarily locked. Try again later.",
            )

        user.failed_logins = 0
        user.locked_until = None

    if not verify_password(
        data.password,
        user.password_hash,
    ):
        user.failed_logins += 1

        if user.failed_logins >= 5:
            user.locked_until = (
                now + timedelta(minutes=15)
            )

        await db.commit()

        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    user.failed_logins = 0
    user.locked_until = None

    await db.commit()

    token = create_token(
        user.id,
        user.role,
    )

    return TokenOut(
        access_token=token,
    )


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
        claim = await create_claim(
            db,
            user,
            data,
        )

        await db.commit()
        await db.refresh(claim)

        return claim

    except IntegrityError as error:
        await db.rollback()

        if is_duplicate_receipt_error(error):
            raise HTTPException(
                status_code=409,
                detail="This receipt is already attached to another claim",
            ) from error

        raise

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

    query = (
        query
        .limit(safe_limit)
        .offset(safe_offset)
    )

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

    claim = await db.get(
        Claim,
        claim_id,
    )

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

    claim = await db.get(
        Claim,
        claim_id,
    )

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
        await replace_claim_expenses(
            db,
            claim,
            data,
        )

        await db.commit()
        await db.refresh(claim)

        return claim

    except IntegrityError as error:
        await db.rollback()

        if is_duplicate_receipt_error(error):
            raise HTTPException(
                status_code=409,
                detail="This receipt is already attached to another claim",
            ) from error

        raise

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
    """Validate and save a receipt using its SHA-256 hash as filename."""

    claim = await db.get(
        Claim,
        claim_id,
    )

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

    if not file_data:
        raise HTTPException(
            status_code=400,
            detail="Empty receipt file",
        )

    file_hash = hashlib.sha256(
        file_data
    ).hexdigest()

    upload_folder = Path(
        settings.UPLOAD_DIR
    )

    upload_folder.mkdir(
        parents=True,
        exist_ok=True,
    )

    (upload_folder / file_hash).write_bytes(
        file_data
    )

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
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
    ),
):
    """Run a claim workflow action after checking the user's role."""

    claim = await db.get(
        Claim,
        claim_id,
    )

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

            await transition(
                db,
                claim,
                action,
            )

        elif action in (
            "approve",
            "return",
            "reject",
        ):
            if user.role != "manager":
                raise HTTPException(
                    status_code=403,
                    detail="Manager role required",
                )

            await transition(
                db,
                claim,
                action,
            )

        elif action == "finance-approve":
            if user.role != "finance":
                raise HTTPException(
                    status_code=403,
                    detail="Finance role required",
                )

            await finance_approve(
                db,
                claim,
            )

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
    """Stream notifications for the logged-in user using SSE."""

    async def event_stream():
        async for message in hub.subscribe(
            str(user.id)
        ):
            yield f"data: {message}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
    )