from fastapi import APIRouter, Depends, HTTPException
from .dependencies import get_memory_repo
from database.repositories import MemoryRepository
from schemas.memory import MemoryUpsertRequest

router = APIRouter(prefix="/memories", tags=["Memories"])


@router.get("/user/{user_id}")
async def list_user_memories(
    user_id: str,
    memory_repo: MemoryRepository = Depends(get_memory_repo),
):
    memories = await memory_repo.get_top_memories(user_id=user_id, limit=50)
    return {"user_id": user_id, "memories": memories}


@router.post("/user/{user_id}")
async def create_user_memory(
    user_id: str,
    req: MemoryUpsertRequest,
    memory_repo: MemoryRepository = Depends(get_memory_repo),
):
    content = req.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Memory content cannot be empty")
    memory = await memory_repo.add(
        user_id=user_id,
        category=req.category,
        content=content,
        importance=req.importance,
    )
    return {"memory": memory}


@router.put("/{memory_id}/user/{user_id}")
async def update_user_memory(
    memory_id: str,
    user_id: str,
    req: MemoryUpsertRequest,
    memory_repo: MemoryRepository = Depends(get_memory_repo),
):
    content = req.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Memory content cannot be empty")
    updated = await memory_repo.update(
        memory_id=memory_id,
        user_id=user_id,
        category=req.category,
        content=content,
        importance=req.importance,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"status": "updated", "memory_id": memory_id}


@router.delete("/{memory_id}/user/{user_id}")
async def delete_user_memory(
    memory_id: str,
    user_id: str,
    memory_repo: MemoryRepository = Depends(get_memory_repo),
):
    deleted = await memory_repo.delete(memory_id=memory_id, user_id=user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"status": "deleted", "memory_id": memory_id}
