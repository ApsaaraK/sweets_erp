# Delivery — full CRUD on delivery app, view-only on inventory
# (needs to see DispatchOrder to know what to deliver).
delivery_group, _ = Group.objects.get_or_create(name="Delivery")
delivery_group.permissions.set(
    perms_for_apps(["delivery"]) | perms_for_apps(["inventory"], actions=("view",))
)

self.stdout.write(self.style.SUCCESS("Role groups created/updated: Admin, HR, Inventory, Delivery, Finance, Supervisor"))