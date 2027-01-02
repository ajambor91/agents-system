// One user for the human's own work, and one for every service, each with its own database.
const { readFileSync } = require("fs");
const admin = db.getSiblingDB("admin");
// Two collections of every database, also of one that does not exist yet: each agent has its own, made by its first entry.
// What is written there can be read and nothing more; a change or a removal needs the human.
const bookKeeper = { roles: [], privileges: ["notes", "domains"].map((collection) => ({ resource: { db: "", collection }, actions: ["find", "insert", "createIndex"] })) };
if (admin.getRole("bookKeeper") === null) admin.createRole({ role: "bookKeeper", ...bookKeeper });
else admin.updateRole("bookKeeper", bookKeeper);
const users = [
  { user: "root", roles: [{ role: "root", db: "admin" }] },
  { user: "office", roles: [{ role: "readWrite", db: "office" }] },
  { user: "data", roles: [{ role: "readWrite", db: "appdb" }] },
  { user: "silva_rerum", roles: [{ role: "bookKeeper", db: "admin" }] },
];
for (const { user, roles } of users) {
  const pwd = readFileSync(`/run/office/${user}.password`, "utf8").trim();
  if (admin.getUser(user) === null) admin.createUser({ user, pwd, roles });
  else admin.updateUser(user, { pwd, roles });
}
