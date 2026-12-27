"""Learn again after new payments: the churn model first, then the revenue forecast.

The payment import starts this in the background, so nobody has to wait for it.
"""

import logging
from datetime import date
from threading import Lock

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.ml import churn, forecast

log = logging.getLogger("uvicorn.error")  # shown in: docker compose logs api

# Two uploads at the same time must not write the same model file together.
one_at_a_time = Lock()


def retrain_churn(session: Session, today: date) -> None:
    bundle = churn.train_final(session, today)
    churn.save_model(bundle)
    churn.score_members(session, bundle, today)
    session.commit()


def remake_forecast(session: Session, today: date) -> None:
    forecast.save_forecast(forecast.make_forecast(session, today))


def learn_from_payments(engine: Engine, today: date) -> None:
    """Never raises an error: the payments are already saved, and the old model stays if this fails."""
    with one_at_a_time:
        for name, step in [("Churn model", retrain_churn), ("Revenue forecast", remake_forecast)]:
            try:
                # Its own session, because the one of the upload is closed by now
                with Session(engine) as session:
                    step(session, today)
                log.info("%s: learned from the new payments", name)
            except (churn.NotEnoughHistory, forecast.NotEnoughHistory) as reason:
                log.info("%s: not updated. %s", name, reason)
            except Exception:
                log.exception("%s: could not learn from the new payments", name)
