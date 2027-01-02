import { Refused, type Ban, type Caller } from "shared-auth";
import type { Operation, Operations } from "shared-service";
import type { Application } from "./applications.ts";
import type { Office } from "./office.ts";

const APPLICATIONS = "data/office/applications";
const RIGHTS = "data/office/rights";
/** Outside data/office, so that a human may give an agent the right to open rooms. */
const CATALOG = "data/catalog";

export const schema = /* GraphQL */ `
  type Application {
    id: ID!, account: String!, actions: [String!]!, resource: String!, scope: String!, days: Int!, reason: String!
    state: String!, createdAt: Int!, expiresAt: Int!, decidedAt: Int, note: String, lifts: [String!]!, grantId: String
    "Bans that stand in the way now."
    bans: [Ban!]!
  }
  type Grant { grantId: ID!, subject: String!, actions: [String!]!, resource: String!, scope: String!, requestId: String, overrides: [String!]!, iat: Int!, exp: Int! }
  type DeadGrant { grantId: ID!, account: String!, code: String! }
  type Ban { banId: ID!, subject: String!, actions: [String!]!, resource: String!, reason: String! }
  type Rights { grants: [Grant!]!, dead: [DeadGrant!]!, bans: [Ban!]! }
  type Given { grant: Grant!, stillBanned: [Ban!]! }
  type Room { place: ID!, purpose: String!, retentionHours: Int!, state: String!, openedBy: String! }
  type Query {
    "Without an account: everybody's."
    applications(account: String): [Application!]!
    rights(account: String): Rights!
  }
  type Mutation {
    apply(actions: [String!]!, resource: String!, scope: String!, days: Int!, reason: String!): Application!
    collect(id: ID!): Application!
    approve(id: ID!, lifts: [String!]!): Application!
    reject(id: ID!, note: String!): Application!
    grant(account: String!, actions: [String!]!, resource: String!, scope: String!, days: Int!, lifts: [String!]!): Given!
    revoke(grantId: ID!): String!
    ban(account: String!, actions: [String!]!, resource: String!, reason: String!): Ban!
    unban(banId: ID!): Boolean!
    "Opens a room or changes its purpose and the life of what is said there."
    openRoom(place: ID!, purpose: String!, retentionHours: Int!): Room!
    closeRoom(place: ID!): Room!
  }
`;

export function operations(office: Office): Operations {
  const applicationView = (application: Application) => ({ ...application, bans: async () => (await office.bansMeeting(application.account, application.resource)).map(banView) });
  /** Deciding about rights stays with the human whatever the grants say. */
  const humanOnly = (resource: string, run: (args: any, by: string) => unknown): Operation => ({
    action: "manage",
    resource: () => resource,
    run: (args, caller: Caller) => {
      if (!office.user(caller.subject).decidesAboutRights) throw new Refused("NO_RIGHT", "Only a human decides about rights");
      return run(args, caller.subject);
    },
  });
  return {
    applications: {
      action: "read",
      resource: ({ account }) => under(APPLICATIONS, account),
      run: async ({ account }) => (await office.applications(account ?? null)).map(applicationView),
    },
    rights: {
      action: "read",
      resource: ({ account }) => under(RIGHTS, account),
      run: ({ account }) => {
        const rights = office.rights(account ?? null);
        return { ...rights, bans: rights.bans.map(banView) };
      },
    },
    apply: {
      action: "append",
      resource: (_args, subject) => under(APPLICATIONS, subject),
      run: async (args, caller) => applicationView(await office.apply(caller.subject, args, args.reason)),
    },
    collect: {
      action: "change",
      resource: (_args, subject) => under(APPLICATIONS, subject),
      run: async ({ id }, caller) => applicationView(await office.collect(caller.subject, caller.kid, id)),
    },
    approve: humanOnly(APPLICATIONS, async ({ id, lifts }, by) => applicationView(await office.approve(by, id, lifts))),
    reject: humanOnly(APPLICATIONS, async ({ id, note }, by) => applicationView(await office.reject(by, id, note))),
    grant: humanOnly(RIGHTS, async (args, by) => {
      const grant = await office.grant(by, args.account, args, args.lifts);
      const bans = await office.bansMeeting(args.account, args.resource);
      return { grant, stillBanned: bans.filter((ban) => !args.lifts.includes(ban.banId)).map(banView) };
    }),
    revoke: humanOnly(RIGHTS, ({ grantId }, by) => office.revoke(by, grantId)),
    ban: humanOnly(RIGHTS, async ({ account, actions, resource, reason }, by) => banView(await office.ban(by, account, actions, resource, reason))),
    unban: humanOnly(RIGHTS, async ({ banId }, by) => (await office.unban(by, banId), true)),
    openRoom: {
      action: "append",
      resource: ({ place }) => `${CATALOG}/${place}`,
      run: ({ place, purpose, retentionHours }, { subject }) => office.openRoom(subject, place, purpose, retentionHours),
    },
    closeRoom: {
      action: "change",
      resource: ({ place }) => `${CATALOG}/${place}`,
      run: ({ place }, { subject }) => office.closeRoom(subject, place),
    },
  };
}

function under(branch: string, account: string | null | undefined): string {
  return account === null || account === undefined ? branch : `${branch}/${account}`;
}

function banView(ban: Ban) {
  return { ...ban, actions: [...ban.actions] };
}
