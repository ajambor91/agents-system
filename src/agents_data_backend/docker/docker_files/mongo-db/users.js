// One user for the human's own work, and one for every service, each with its own database.
const { readFileSync } = require("fs");
const users = [
  { user: "root", roles: [{ role: "root", db: "admin" }] },
  { user: "office", roles: [{ role: "readWrite", db: "office" }] },
  { user: "data", roles: [{ role: "readWrite", db: "appdb" }] },
];
const admin = db.getSiblingDB("admin");
for (const { user, roles } of users) {
  const pwd = readFileSync(`/run/office/${user}.password`, "utf8").trim();
  if (admin.getUser(user) === null) admin.createUser({ user, pwd, roles });
  else admin.updateUser(user, { pwd, roles });
}
