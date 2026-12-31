from django.db import models

from undine import Entrypoint, Field, QueryType, RootType


class Task(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=255)


class TaskType(QueryType[Task]):
    pk = Field()
    name = Field()


class Query(RootType):
    task = Entrypoint(TaskType)
