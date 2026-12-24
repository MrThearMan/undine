from undine.relay import from_global_id, to_global_id

global_id = to_global_id("TaskType", 1)

typename, object_id = from_global_id(global_id)
assert typename == "TaskType"
assert object_id == 1
