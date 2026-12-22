from django.db.models import OuterRef

from undine import Field, QueryType
from undine.db.expressions import SubqueryCount

from .models import Task


class TaskType(QueryType[Task]):
    copies = Field(SubqueryCount(Task.objects.filter(name=OuterRef("name"))))
