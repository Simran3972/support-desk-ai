from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..models import Order, Refund, User
from ..schemas import OrderDetail, OrderOut
from ..security import current_user, is_staff

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.get("", response_model=list[OrderOut])
def list_orders(db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.query(Order)
    if not is_staff(user):
        q = q.filter(Order.customer_id == user.id)
    return q.order_by(Order.id.desc()).all()


@router.get("/{order_id}", response_model=OrderDetail)
def get_order(order_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    o = db.get(Order, order_id)
    if not o or (not is_staff(user) and o.customer_id != user.id):
        raise AppError(404, "not_found", "Order not found.")
    refunds = db.query(Refund).filter_by(order_id=o.id).order_by(Refund.id).all()
    return OrderDetail.model_validate({**OrderOut.model_validate(o).model_dump(), "refunds": refunds})
