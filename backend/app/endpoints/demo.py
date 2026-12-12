from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session as DbSession

from app.core import auth, demo
from app.database import get_db
from app.endpoints.deps import get_current_demo_account, get_current_system_admin
from app.models import DemoAccount, User
from app.schemas import (
    DemoAccountAdminOut,
    DemoAccountCreate,
    DemoAccountOut,
    DemoAccountPreviewOut,
    DemoAssistantOut,
    DemoAssistantUpdate,
    DemoBookingOut,
    DemoBookingWrite,
    DemoLocationOut,
    DemoLocationUpdate,
    PathId,
)

router = APIRouter(prefix="/api/demo", tags=["demo"])
admin_router = APIRouter(
    prefix="/api/system/demo-accounts", tags=["demo-admin"], dependencies=[Depends(get_current_system_admin)]
)


@admin_router.get("", response_model=list[DemoAccountAdminOut])
def list_demo_accounts(db: DbSession = Depends(get_db)):
    return demo.list_demo_accounts(db)


@admin_router.post("", response_model=DemoAccountAdminOut, status_code=status.HTTP_201_CREATED)
def create_demo_account(
    payload: DemoAccountCreate,
    current_admin: User = Depends(get_current_system_admin),
    db: DbSession = Depends(get_db),
):
    return demo.create_demo_account(db, current_admin, payload)


@admin_router.get("/{account_id}", response_model=DemoAccountPreviewOut)
def preview_demo_account(account_id: PathId, db: DbSession = Depends(get_db)):
    return demo.preview_demo_account(db, account_id)


@admin_router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_demo_account(account_id: PathId, db: DbSession = Depends(get_db)):
    demo.delete_demo_account(db, account_id)


@router.get("/me", response_model=DemoAccountOut)
def demo_me(account: DemoAccount = Depends(get_current_demo_account)):
    return auth.demo_account_out(account)


@router.get("/assistant", response_model=DemoAssistantOut)
def get_demo_assistant(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    return demo.get_demo_assistant(db, account)


@router.put("/assistant", response_model=DemoAssistantOut)
def update_demo_assistant(
    payload: DemoAssistantUpdate,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
    return demo.update_demo_assistant(db, account, payload)


@router.post("/setup/complete", response_model=DemoAccountOut)
def complete_demo_setup(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    return demo.complete_demo_setup(db, account)


@router.get("/location", response_model=DemoLocationOut)
def get_demo_location(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    return demo.get_demo_location(db, account)


@router.put("/location", response_model=DemoLocationOut)
def update_demo_location(
    payload: DemoLocationUpdate,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
    return demo.update_demo_location(db, account, payload)


@router.get("/bookings", response_model=list[DemoBookingOut])
def list_demo_bookings(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    return demo.list_demo_bookings(db, account)


@router.post("/bookings", response_model=DemoBookingOut, status_code=status.HTTP_201_CREATED)
def create_demo_booking(
    payload: DemoBookingWrite,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
    return demo.create_demo_booking(db, account, payload)


@router.delete("/bookings/{booking_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_demo_booking(
    booking_id: PathId,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
    demo.delete_demo_booking(db, account, booking_id)
