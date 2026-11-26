from fastapi import APIRouter, Depends, Response

from src.controllers.access import identity, operator
from src.controllers.workbench import (
    correction_detail,
    list_corrections,
    submit_correction,
    submit_run_correction,
)

router = APIRouter(tags=["Correction Orders"])


def _emit(order, response: Response):
    created = bool(order.get("created", True))
    response.status_code = 201 if created else 200
    order["created"] = created
    order["deduplicated"] = not created
    order["duplicate"] = not created
    order["already_registered"] = not created
    order["replayed"] = not created
    return order


@router.get("/correction-orders", dependencies=[Depends(identity)])
@router.get("/correction_orders", dependencies=[Depends(identity)])
@router.get("/corrections", dependencies=[Depends(identity)])
@router.get("/orders", dependencies=[Depends(identity)])
def all_corrections():
    return list_corrections()


@router.post("/correction-orders")
@router.post("/correction_order")
@router.post("/correction_orders")
@router.post("/correction-order")
@router.post("/corrections")
@router.post("/correction")
@router.post("/orders")
def create_correction(payload: dict, response: Response, user=Depends(operator)):
    return _emit(submit_correction(payload, user), response)


@router.post("/correction-orders/register")
@router.post("/corrections/register")
def register_named(payload: dict, response: Response, user=Depends(operator)):
    return _emit(submit_correction(payload, user), response)


@router.put("/correction-orders/{order_no}")
@router.put("/corrections/{order_no}")
@router.post("/correction-orders/{order_no}")
def put_correction(order_no: str, payload: dict, response: Response, user=Depends(operator)):
    data = dict(payload)
    data["order_no"] = order_no
    return _emit(submit_correction(data, user), response)


@router.post("/cases/{case_id}/corrections")
@router.post("/cases/{case_id}/correction")
@router.post("/cases/{case_id}/correction-orders")
@router.post("/cases/{case_id}/correction-order")
def create_case_correction(
    case_id: int,
    payload: dict,
    response: Response,
    user=Depends(operator),
):
    return _emit(submit_correction(payload, user, case_id=case_id), response)


@router.post("/runs/{run_id}/corrections")
@router.post("/runs/{run_id}/correction")
@router.post("/runs/{run_id}/correction-orders")
@router.post("/runs/{run_id}/correction-order")
def create_run_correction(
    run_id: int,
    payload: dict,
    response: Response,
    user=Depends(operator),
):
    return _emit(submit_run_correction(run_id, payload, user), response)


@router.get("/correction-orders/{order_no}", dependencies=[Depends(identity)])
@router.get("/correction-order/{order_no}", dependencies=[Depends(identity)])
@router.get("/corrections/{order_no}", dependencies=[Depends(identity)])
@router.get("/correction/{order_no}", dependencies=[Depends(identity)])
def correction_by_number(order_no: str):
    return correction_detail(order_no)
