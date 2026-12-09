def validate_fields(instance, fields):
    """
    The model's own validation (max_length, choices, validators, uniqueness…) of
    only these fields: for services that change some fields of an object. Raises
    ValidationError by field.
    """
    fields = set(fields)
    instance.full_clean(exclude=[field.name for field in instance._meta.fields if field.name not in fields])
