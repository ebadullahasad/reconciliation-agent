from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ReconciliationResult
from app.schemas import ReconciliationResultOut

router = APIRouter(prefix="/reconcile", tags=["reconcile"])


@router.get("/results", response_model=list[ReconciliationResultOut])
def list_results(db: Session = Depends(get_db)):
    return db.query(ReconciliationResult).all()
