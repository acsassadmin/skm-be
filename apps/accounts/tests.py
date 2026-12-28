from types import SimpleNamespace

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import (
    Module,
    Role,
    RoleModulePermission,
    RoleSubModulePermission,
    SubModule,
    User,
)
from accounts.serializers import ModuleSerializer
from accounts.services.permission_service import build_user_permissions_payload
from utils.permissions import HasSubModulePermission

LOC_MEM_CACHE = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
}


def make_user(email, roles=(), **kwargs):
    user = User.objects.create_user(
        username=email,
        email=email,
        password="testpass123",
        full_name=email.split("@")[0].title(),
        is_approved=True,
        **kwargs,
    )
    if roles:
        user.roles.add(*roles)
    return user


@override_settings(CACHES=LOC_MEM_CACHE)
class SubModulePermissionBase(TestCase):
    def setUp(self):
        cache.clear()
        self.admin_role = Role.objects.create(name="Admin", code="ADMIN")
        self.dealer_role = Role.objects.create(name="Dealer", code="DEALER")
        self.customer_role = Role.objects.create(name="Customer", code="CUSTOMER")

        self.orders = Module.objects.create(
            name="Orders", navigate_route="/orders"
        )
        self.catalogue = Module.objects.create(
            name="Catalogue", navigate_route="/catalogue"
        )
        self.returns = SubModule.objects.create(
            module=self.orders, name="Returns", navigate_route="/orders/returns"
        )
        self.invoices = SubModule.objects.create(
            module=self.orders, name="Invoices", navigate_route="/orders/invoices"
        )
        self.brands = SubModule.objects.create(
            module=self.catalogue, name="Brands", navigate_route="/catalogue/brands"
        )

        self.admin_user = make_user("admin@test.com", roles=[self.admin_role])
        self.dealer = make_user("dealer@test.com", roles=[self.dealer_role])
        self.customer = make_user("customer@test.com", roles=[self.customer_role])
        self.superuser = User.objects.create_superuser(
            username="root@test.com",
            email="root@test.com",
            password="testpass123",
            full_name="Root",
        )

        # Dealer: submodule-only rights (no parent module permission).
        RoleSubModulePermission.objects.create(
            role=self.dealer_role,
            submodule=self.returns,
            is_view=True,
            is_update=True,
        )
        # Customer: module-only rights.
        RoleModulePermission.objects.create(
            role=self.customer_role, module=self.orders, is_view=True
        )

    def modules_by_name(self, user):
        payload = build_user_permissions_payload(user)
        return {m["name"]: m for m in payload["modules"]}


@override_settings(CACHES=LOC_MEM_CACHE)
class UserPermissionsPayloadTests(SubModulePermissionBase):
    def test_submodule_visible_without_module_permission(self):
        modules = self.modules_by_name(self.dealer)
        self.assertIn("Orders", modules)
        self.assertFalse(modules["Orders"]["is_view"])  # container only
        subs = {s["name"]: s for s in modules["Orders"]["submodules"]}
        self.assertEqual(set(subs), {"Returns"})  # Invoices not granted
        self.assertTrue(subs["Returns"]["is_view"])
        self.assertTrue(subs["Returns"]["is_update"])
        self.assertFalse(subs["Returns"]["is_delete"])
        self.assertNotIn("Catalogue", modules)

    def test_flags_merge_across_roles(self):
        self.dealer.roles.add(self.customer_role)
        modules = self.modules_by_name(self.dealer)
        self.assertTrue(modules["Orders"]["is_view"])  # from CUSTOMER role
        subs = {s["name"]: s for s in modules["Orders"]["submodules"]}
        self.assertTrue(subs["Returns"]["is_update"])  # from DEALER role

    def test_superuser_gets_all_modules_and_submodules(self):
        modules = self.modules_by_name(self.superuser)
        self.assertEqual(set(modules), {"Orders", "Catalogue"})
        self.assertTrue(modules["Orders"]["is_delete"])
        sub_names = {s["name"] for s in modules["Orders"]["submodules"]}
        self.assertEqual(sub_names, {"Returns", "Invoices"})

    def test_inactive_submodule_excluded(self):
        self.returns.is_active = False
        self.returns.save(update_fields=["is_active"])
        self.assertNotIn("Orders", self.modules_by_name(self.dealer))


@override_settings(CACHES=LOC_MEM_CACHE)
class HasSubModulePermissionTests(SubModulePermissionBase):
    def req(self, user):
        return SimpleNamespace(user=user)

    def test_independent_of_parent_module(self):
        perm = HasSubModulePermission.for_submodule("Orders", "Returns", "is_update")()
        # Dealer has no Orders module permission, yet passes.
        self.assertTrue(perm.has_permission(self.req(self.dealer), None))
        self.assertFalse(
            HasSubModulePermission.for_submodule("Orders", "Returns", "is_delete")().has_permission(
                self.req(self.dealer), None
            )
        )
        self.assertFalse(
            HasSubModulePermission.for_submodule("Orders", "Invoices", "is_view")().has_permission(
                self.req(self.dealer), None
            )
        )

    def test_route_variant_and_case_insensitive_names(self):
        perm = HasSubModulePermission.for_submodule_route("/ORDERS/RETURNS", "is_view")()
        self.assertTrue(perm.has_permission(self.req(self.dealer), None))
        perm = HasSubModulePermission.for_submodule("orders", "returns", "is_view")()
        self.assertTrue(perm.has_permission(self.req(self.dealer), None))

    def test_superuser_unapproved_and_inactive(self):
        perm = HasSubModulePermission.for_submodule("Orders", "Returns", "is_delete")()
        self.assertTrue(perm.has_permission(self.req(self.superuser), None))

        self.dealer.is_approved = False
        self.dealer.save(update_fields=["is_approved"])
        self.assertFalse(perm.has_permission(self.req(self.dealer), None))

        self.dealer.is_approved = True
        self.dealer.is_active = True
        self.dealer.save(update_fields=["is_approved", "is_active"])
        self.returns.is_active = False
        self.returns.save(update_fields=["is_active"])
        view_perm = HasSubModulePermission.for_submodule("Orders", "Returns", "is_view")()
        self.assertFalse(view_perm.has_permission(self.req(self.dealer), None))

    def test_invalid_action_rejected(self):
        with self.assertRaises(ValueError):
            HasSubModulePermission.for_submodule("Orders", "Returns", "is_hack")


@override_settings(CACHES=LOC_MEM_CACHE)
class SubModuleAPITests(SubModulePermissionBase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def test_admin_crud_and_module_filter(self):
        self.client.force_authenticate(self.admin_user)
        resp = self.client.post(
            "/api/auth/submodules/",
            {"module": self.orders.id, "name": "Refunds", "navigate_route": "/orders/refunds"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        sub_id = resp.data["data"]["id"]

        resp = self.client.get(f"/api/auth/submodules/?module_id={self.orders.id}")
        self.assertEqual(
            {s["name"] for s in resp.data["data"]}, {"Returns", "Invoices", "Refunds"}
        )

        resp = self.client.put(
            f"/api/auth/submodules/?id={sub_id}", {"is_active": False}, format="json"
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertFalse(resp.data["data"]["is_active"])

        resp = self.client.delete(f"/api/auth/submodules/?id={sub_id}")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertFalse(SubModule.objects.filter(id=sub_id).exists())

    def test_duplicate_name_within_module_rejected_other_module_ok(self):
        self.client.force_authenticate(self.admin_user)
        resp = self.client.post(
            "/api/auth/submodules/",
            {"module": self.orders.id, "name": "Returns"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400, resp.data)

        resp = self.client.post(
            "/api/auth/submodules/",
            {"module": self.catalogue.id, "name": "Returns"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.data)

    def test_non_admin_cannot_write_but_can_read(self):
        self.client.force_authenticate(self.dealer)
        resp = self.client.get("/api/auth/submodules/")
        self.assertEqual(resp.status_code, 200, resp.data)
        resp = self.client.post(
            "/api/auth/submodules/",
            {"module": self.orders.id, "name": "Nope"},
            format="json",
        )
        self.assertEqual(resp.status_code, 403, resp.data)


@override_settings(CACHES=LOC_MEM_CACHE)
class RoleSubModulePermissionAPITests(SubModulePermissionBase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.admin_user)

    def test_upsert_create_then_update(self):
        url = "/api/auth/role-submodule-permissions/"
        resp = self.client.post(
            url,
            {"role": self.customer_role.id, "submodule": self.invoices.id, "is_view": True},
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        perm_id = resp.data["data"]["id"]

        resp = self.client.post(
            url,
            {
                "role": self.customer_role.id,
                "submodule": self.invoices.id,
                "is_view": True,
                "is_download": True,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["data"]["id"], perm_id)
        self.assertTrue(resp.data["data"]["is_download"])
        self.assertEqual(
            RoleSubModulePermission.objects.filter(
                role=self.customer_role, submodule=self.invoices
            ).count(),
            1,
        )

    def test_missing_submodule_bad_request_and_filters(self):
        resp = self.client.post(
            "/api/auth/role-submodule-permissions/",
            {"role": self.customer_role.id},
            format="json",
        )
        self.assertEqual(resp.status_code, 400, resp.data)

        resp = self.client.get(
            f"/api/auth/role-submodule-permissions/?role_id={self.dealer_role.id}"
        )
        self.assertEqual(len(resp.data["data"]), 1)
        self.assertEqual(resp.data["data"][0]["submodule_name"], "Returns")
        self.assertEqual(resp.data["data"][0]["module_name"], "Orders")

        resp = self.client.get(
            f"/api/auth/role-submodule-permissions/?module_id={self.catalogue.id}"
        )
        self.assertEqual(resp.data["data"], [])

    def test_put_delete_and_non_admin_write_blocked(self):
        perm = RoleSubModulePermission.objects.get(role=self.dealer_role)
        resp = self.client.put(
            f"/api/auth/role-submodule-permissions/?id={perm.id}",
            {"is_delete": True},
            format="json",
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data["data"]["is_delete"])

        self.client.force_authenticate(self.dealer)
        resp = self.client.post(
            "/api/auth/role-submodule-permissions/",
            {"role": self.dealer_role.id, "submodule": self.brands.id},
            format="json",
        )
        self.assertEqual(resp.status_code, 403, resp.data)

        self.client.force_authenticate(self.admin_user)
        resp = self.client.delete(f"/api/auth/role-submodule-permissions/?id={perm.id}")
        self.assertEqual(resp.status_code, 200, resp.data)


class ModuleSerializerTests(SubModulePermissionBase):
    def test_module_serializer_nests_submodules(self):
        data = ModuleSerializer(self.orders).data
        self.assertEqual(
            {s["name"] for s in data["submodules"]}, {"Returns", "Invoices"}
        )
