"""Role -> Module / SubModule permission resolution.

Kept out of views so the merged-payload logic can be reused/tested without HTTP.
Flags are OR-merged across all of a user's active roles (a user may hold
multiple roles via User.roles M2M).
"""

from accounts.models import Module, RoleModulePermission, RoleSubModulePermission

ACTION_FLAGS = ("is_view", "is_upload", "is_update", "is_delete", "is_download")


def _blank_flags():
    return {flag: False for flag in ACTION_FLAGS}


def _merge(target, source_perm):
    for flag in ACTION_FLAGS:
        target[flag] |= bool(getattr(source_perm, flag))


def _superuser_payload():
    modules = []
    for module in Module.objects.filter(is_active=True).prefetch_related("sub_modules"):
        modules.append(
            {
                "id": module.id,
                "name": module.name,
                "navigate_route": module.navigate_route,
                **{flag: True for flag in ACTION_FLAGS},
                "submodules": [
                    {
                        "id": sub.id,
                        "module_id": module.id,
                        "name": sub.name,
                        "navigate_route": sub.navigate_route,
                        **{flag: True for flag in ACTION_FLAGS},
                    }
                    for sub in module.sub_modules.all()
                    if sub.is_active
                ],
            }
        )
    return {"roles": ["SUPERUSER"], "modules": modules}


def build_user_permissions_payload(user):
    """Return {'roles': [...], 'modules': [...]} for GET /api/auth/permissions/.

    Each module entry carries its visible submodules under 'submodules'.
    A module is included when the user can view the module itself OR any of
    its submodules (submodule rights are independent of module rights).
    """
    if user.is_superuser:
        return _superuser_payload()

    role_ids = list(
        user.roles.filter(is_active=True).values_list("id", flat=True)
    )
    module_perms = (
        RoleModulePermission.objects.filter(
            role_id__in=role_ids, module__is_active=True
        )
        .select_related("module")
        .only("role_id", "module_id", *ACTION_FLAGS, "module__name", "module__navigate_route")
    )
    submodule_perms = (
        RoleSubModulePermission.objects.filter(
            role_id__in=role_ids,
            sub_module__is_active=True,
            sub_module__module__is_active=True,
        )
        .select_related("sub_module__module")
        .only(
            "role_id",
            "sub_module_id",
            *ACTION_FLAGS,
            "sub_module__name",
            "sub_module__navigate_route",
            "sub_module__module_id",
            "sub_module__module__name",
            "sub_module__module__navigate_route",
        )
    )

    merged = {}  # module_id -> payload entry
    submodule_index = {}  # sub_module_id -> payload entry

    def module_entry(module):
        if module.id not in merged:
            merged[module.id] = {
                "id": module.id,
                "name": module.name,
                "navigate_route": module.navigate_route,
                **_blank_flags(),
                "submodules": [],
            }
        return merged[module.id]

    for perm in module_perms.iterator():
        _merge(module_entry(perm.module), perm)

    module_refs = {}  # module_id -> (name, navigate_route), seen via submodules
    for perm in submodule_perms.iterator():
        module_refs[perm.sub_module.module_id] = (
            perm.sub_module.module.name,
            perm.sub_module.module.navigate_route,
        )
        entry = submodule_index.get(perm.sub_module_id)
        if entry is None:
            entry = {
                "id": perm.sub_module_id,
                "module_id": perm.sub_module.module_id,
                "name": perm.sub_module.name,
                "navigate_route": perm.sub_module.navigate_route,
                **_blank_flags(),
            }
            submodule_index[perm.sub_module_id] = entry
        _merge(entry, perm)

    for entry in submodule_index.values():
        if not entry["is_view"]:
            continue
        parent = merged.get(entry["module_id"])
        if parent is None:
            name, route = module_refs.get(entry["module_id"], ("", None))
            parent = {
                "id": entry["module_id"],
                "name": name,
                "navigate_route": route,
                **_blank_flags(),
                "submodules": [],
            }
            merged[entry["module_id"]] = parent
        parent["submodules"].append(entry)

    modules = [
        item
        for item in merged.values()
        if item["is_view"] or item["submodules"]
    ]
    return {
        "roles": list(
            user.roles.filter(is_active=True).values_list("code", flat=True)
        ),
        "modules": modules,
    }