from typing import List, Dict, Any

from metadata.db import _conn
from api.logger import get_logger

logger = get_logger("metadata.work_orders")


def upsert_work_orders(work_orders: List[Dict[str, Any]]):
    """Insert or update work orders in the database."""

    if not work_orders:
        logger.warning("No work orders to insert")
        return

    query = """
    INSERT INTO work_orders (
        work_order_id,
        location,
        tasks,
        scope,
        equipment_ids,
        user_id,
        document_name
    )
    VALUES (
        COALESCE(%s, 'WO-' || nextval('work_order_seq')),
        %s, %s, %s, %s, %s, %s
    )
    ON CONFLICT (work_order_id) DO UPDATE SET
        location = EXCLUDED.location,
        tasks = EXCLUDED.tasks,
        scope = EXCLUDED.scope,
        equipment_ids = EXCLUDED.equipment_ids,
        user_id = EXCLUDED.user_id,
        document_name = EXCLUDED.document_name;
    """

    try:
        with _conn() as conn:
            with conn.cursor() as cur:

                inserted_count = 0

                for wo in work_orders:
                    work_order_id = wo.get("work_order_id")

                    try:
                        cur.execute(
                            query,
                            (
                                work_order_id,
                                wo.get("location", ""),
                                wo.get("tasks", ""),
                                wo.get("scope", ""),
                                wo.get("equipment_ids", []) or [],
                                wo.get("user_id", None),
                                wo.get("document_name", ""),
                            ),
                        )
                        inserted_count += 1

                    except Exception:
                        logger.exception(
                            "Failed inserting single work order",
                            extra={"work_order_id": work_order_id},
                        )
                        continue

        logger.info(
            "Work orders stored",
            extra={"count": inserted_count}
        )

    except Exception:
        logger.exception("DB insert failed")
        raise
