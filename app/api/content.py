"""Public read-only portfolio endpoints (same paths and JSON as the Django API)."""

from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import joinedload, selectinload

from app.dependencies import DbSession
from app.models import Experience, Profile, Project, Reward, SkillCategory
from app.schemas import (
    DetailResponse,
    ExperienceResponse,
    ProfileResponse,
    ProjectResponse,
    RewardResponse,
    SkillCategoryResponse,
)

router = APIRouter()

NOT_FOUND = {404: {"model": DetailResponse}}


async def _one_or_404(db: DbSession, stmt: Select[Any], what: str) -> Any:
    obj = (await db.scalars(stmt)).first()
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"{what} not found.")
    return obj


async def _all(db: DbSession, stmt: Select[Any]) -> Sequence[Any]:
    return (await db.scalars(stmt)).all()


# --- Profile -----------------------------------------------------------------

_profile_query = select(Profile).options(joinedload(Profile.user))


@router.get(
    "/profile-data/",
    response_model=ProfileResponse,
    responses={404: {"model": DetailResponse}},
    summary="Get the portfolio owner's profile",
    description="Returns the first profile only (single object, not a list).",
    tags=["profile"],
)
async def get_profile_data(db: DbSession):
    profile = (await db.scalars(_profile_query.order_by(Profile.id).limit(1))).first()
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No profiles found.")
    return profile


@router.get(
    "/profile-data/{profile_id}/",
    response_model=ProfileResponse,
    responses=NOT_FOUND,
    tags=["profile"],
)
async def get_profile_by_id(profile_id: int, db: DbSession):
    return await _one_or_404(db, _profile_query.where(Profile.id == profile_id), "Profile")


# --- Skills ------------------------------------------------------------------

_skills_query = select(SkillCategory).options(selectinload(SkillCategory.skills))


@router.get("/skills/", response_model=list[SkillCategoryResponse], tags=["skills"])
async def list_skills(db: DbSession):
    return await _all(db, _skills_query.order_by(SkillCategory.id))


@router.get(
    "/skills/{category_id}/",
    response_model=SkillCategoryResponse,
    responses=NOT_FOUND,
    tags=["skills"],
)
async def get_skill_category(category_id: int, db: DbSession):
    return await _one_or_404(
        db,
        _skills_query.where(SkillCategory.id == category_id),
        "Skill category",
    )


# --- Experience --------------------------------------------------------------


@router.get("/experience/", response_model=list[ExperienceResponse], tags=["experience"])
async def list_experience(db: DbSession):
    return await _all(
        db,
        select(Experience).order_by(
            Experience.start_date.desc(),
            Experience.end_date.desc().nulls_first(),  # Postgres DESC default
            Experience.id,
        ),
    )


@router.get(
    "/experience/{experience_id}/",
    response_model=ExperienceResponse,
    responses=NOT_FOUND,
    tags=["experience"],
)
async def get_experience(experience_id: int, db: DbSession):
    return await _one_or_404(
        db,
        select(Experience).where(Experience.id == experience_id),
        "Experience",
    )


# --- Projects ----------------------------------------------------------------


@router.get("/projects/", response_model=list[ProjectResponse], tags=["projects"])
async def list_projects(db: DbSession):
    # Django model had no ordering, so Postgres returned rows in an unspecified
    # order. Ordering by id makes the response deterministic.
    return await _all(db, select(Project).order_by(Project.id))


@router.get(
    "/projects/{project_id}/",
    response_model=ProjectResponse,
    responses=NOT_FOUND,
    tags=["projects"],
)
async def get_project(project_id: int, db: DbSession):
    return await _one_or_404(db, select(Project).where(Project.id == project_id), "Project")


# --- Rewards -----------------------------------------------------------------


@router.get("/rewards/", response_model=list[RewardResponse], tags=["rewards"])
async def list_rewards(db: DbSession):
    return await _all(
        db,
        select(Reward).order_by(Reward.date_earned.desc().nulls_first(), Reward.id),
    )


@router.get(
    "/rewards/{reward_id}/",
    response_model=RewardResponse,
    responses=NOT_FOUND,
    tags=["rewards"],
)
async def get_reward(reward_id: int, db: DbSession):
    return await _one_or_404(db, select(Reward).where(Reward.id == reward_id), "Reward")
