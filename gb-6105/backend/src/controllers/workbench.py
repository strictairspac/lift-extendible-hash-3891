from redis.exceptions import RedisError
from src.config.resources import cache, engine
from src.services import cases, corrections, reviews, runs


def new_case(data, user):
    with engine.begin() as db:
        return cases.create(db, data, user["username"])


def new_run(case_id, data, user):
    with engine.begin() as db:
        run = runs.enqueue(db, case_id, data.parameter, user["username"])
    try:
        cache.lpush("workbench:wake", str(run["id"]))
        cache.ltrim("workbench:wake", 0, 99)
    except RedisError:
        # The database holds the durable queue. The worker also polls it.
        pass
    return run


def new_review(run_id, data, user):
    with engine.begin() as db:
        return reviews.sign(db, run_id, data, user["username"])


def submit_correction(data, user, case_id=None):
    with engine.begin() as db:
        return corrections.register(db, data, user["username"], case_id=case_id)


def submit_run_correction(run_id, data, user):
    with engine.begin() as db:
        run = runs.get(db, run_id)
        return corrections.register(db, data, user["username"], case_id=run["case_id"])


def list_corrections():
    with engine.connect() as db:
        return corrections.list_orders(db)


def correction_detail(order_no):
    with engine.connect() as db:
        return corrections.get(db, order_no)


def recheck_run(run_id):
    with engine.connect() as db:
        return runs.recheck(db, run_id)


def inspect_case(case_id, parameter=None):
    with engine.connect() as db:
        return runs.inspect_case(db, case_id, parameter)
