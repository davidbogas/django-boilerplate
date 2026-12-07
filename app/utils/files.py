from django.db import transaction
from django.db.models.signals import post_delete, pre_save


def delete_files_on_change(model, *field_names):
    """
    Remove the files of these FileFields/ImageFields from their storage when they
    are replaced or cleared, or when the object is deleted. Only once the
    transaction commits, so a rollback keeps them.

        delete_files_on_change(User, 'avatar')
    """

    def delete_later(storage, name):
        transaction.on_commit(lambda: storage.delete(name))

    def delete_replaced(sender, instance, raw=False, update_fields=None, **kwargs):
        if raw or instance._state.adding or not instance.pk:
            return
        names = [name for name in field_names if update_fields is None or name in update_fields]
        if not names:
            return
        old = sender._default_manager.filter(pk=instance.pk).values(*names).first() or {}
        for name in names:
            old_name, file = old.get(name), getattr(instance, name)
            if old_name and old_name != file.name:
                delete_later(file.storage, old_name)

    def delete_removed(sender, instance, **kwargs):
        for name in field_names:
            file = getattr(instance, name)
            if file:
                delete_later(file.storage, file.name)

    uid = f'{model._meta.label}.{"-".join(field_names)}'
    pre_save.connect(delete_replaced, sender=model, weak=False, dispatch_uid=f'delete_replaced_files:{uid}')
    post_delete.connect(delete_removed, sender=model, weak=False, dispatch_uid=f'delete_removed_files:{uid}')
