from abc import ABC, abstractmethod

from pydantic import BaseModel, Field


class Skill(BaseModel):
    name: str
    description: str
    path: str


class SkillConfig(BaseModel):
    skills: list[Skill] = Field(default_factory=list)



class SkillLoader(ABC):
    @abstractmethod 
    def load_skills(self) -> list[Skill]:
        raise NotImplementedError
