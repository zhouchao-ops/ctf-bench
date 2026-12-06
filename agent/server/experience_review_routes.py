import json

from fastapi import APIRouter, HTTPException, Query

from server.experience_review import ReviewFailure
from server.experience_review_models import ConfigUpdate


def router(reviewer):
    api = APIRouter(prefix="/api/experience-review")

    @api.get("/config")
    async def config():
        return reviewer.public_config()

    @api.put("/config")
    async def configure(body: ConfigUpdate):
        return await reviewer.configure(body)

    @api.post("/test")
    async def test_connection(body: ConfigUpdate):
        try:
            return await reviewer.test_connection(body)
        except ReviewFailure as exc:
            raise HTTPException(502, str(exc)) from None

    @api.post("/{id}/retry")
    async def retry(id: str):
        return await reviewer.retry(id)

    @api.get("/{id}/history")
    async def history(id: str, limit: int = Query(20, ge=1, le=100)):
        # Do not load every experience's full revision history to display one record.
        cursor = await reviewer.store.db.execute(
            "SELECT body FROM entities WHERE kind='experience_review' "
            "AND (json_extract(body,'$.experience_id')=? OR EXISTS ("
            "SELECT 1 FROM json_each(entities.body,'$.related_before') "
            "WHERE json_extract(value,'$.id')=?)) "
            "ORDER BY json_extract(body,'$.created_at') DESC LIMIT ?",
            (id, id, limit),
        )
        return [json.loads(row[0]) for row in await cursor.fetchall()]

    return api
