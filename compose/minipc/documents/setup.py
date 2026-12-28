"""Accounts and permissions of the document archive. Can be repeated at any time.

    docker compose exec -T -e PEOPLE="alex sam" documents python3 manage.py shell < documents/setup.py

Run it once BEFORE anybody signs in: Paperless-ngx makes the very first account an administrator, who sees
the documents of everybody. Run it again after a new person has signed in for the first time.
"""

import os

from django.contrib.auth.models import Group, Permission, User
from documents.models import Workflow, WorkflowAction, WorkflowTrigger
from rest_framework.authtoken.models import Token

# People may read, add and edit. Who sees which document is decided by its owner.
readers, _ = Group.objects.get_or_create(name="readers")
allowed = [f"{verb}_document" for verb in ("view", "add", "change", "delete")]
allowed += [
    f"{verb}_{kind}"
    for verb in ("view", "add", "change")
    for kind in ("tag", "correspondent", "documenttype", "savedview", "note", "uisettings")
]
readers.permissions.set(Permission.objects.filter(content_type__app_label="documents", codename__in=allowed))

# For applications that hand over documents: may add, sees nothing.
upload, _ = User.objects.get_or_create(username="upload")
upload.set_unusable_password()
upload.is_staff = upload.is_superuser = False
upload.save()
upload.groups.clear()
upload.user_permissions.set(
    Permission.objects.filter(content_type__app_label="documents", codename="add_document")
)
token, _ = Token.objects.get_or_create(user=upload)
print(f"token of the account 'upload': {token.key}")

# Documents without an owner are visible to every reader. So a file "alex__invoice.pdf" that an application
# hands over belongs to alex.
for name in os.environ.get("PEOPLE", "").split():
    person = User.objects.filter(username=name).first()
    if person is None:
        print(f"{name}: has not signed in yet, run this again afterwards")
        continue
    workflow, new = Workflow.objects.get_or_create(name=f"owner {name}", defaults={"order": 1})
    if new:
        trigger = WorkflowTrigger.objects.create(
            type=WorkflowTrigger.WorkflowTriggerType.CONSUMPTION,
            sources=[str(WorkflowTrigger.DocumentSourceChoices.API_UPLOAD.value)],
            filter_filename=f"{name}__*",
        )
        action = WorkflowAction.objects.create(
            type=WorkflowAction.WorkflowActionType.ASSIGNMENT, assign_owner=person
        )
        workflow.triggers.add(trigger)
        workflow.actions.add(action)
    print(f"{name}: ready")

for user in User.objects.filter(is_superuser=True):
    print(f"warning: {user.username} is an administrator and sees all documents")
