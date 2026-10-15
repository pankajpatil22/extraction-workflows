"""Pure, deterministic plan operations shared by validation and Temporal replay."""


def reference(ref, inputs, steps):
    p = ref.split(".")
    if p[0] == "input":
        return inputs.get(p[1])
    return steps[p[1]][p[2]]


def condition(value, operator, expected=None):
    if operator == "exists":
        return value is not None and value != "" and value != []
    if operator == "equals":
        return value == expected
    if operator == "is_true":
        return value is True
    raise ValueError("Unsupported condition operator")
