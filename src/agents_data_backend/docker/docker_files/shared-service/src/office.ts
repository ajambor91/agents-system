import { Gate, OfficeFiles } from "shared-auth";

/** The gate over the office's directories, mounted into every service (docker-compose.yml). */
export function createGate(service: string): Gate {
  const files = new OfficeFiles({
    publicDirectory: process.env.OFFICE_PUBLIC_DIR ?? "/office/public",
    registryDirectory: process.env.OFFICE_REGISTRY_DIR ?? "/office/registry",
  });
  const gate = new Gate(service, files);
  if (!gate.hasHardBarrier) console.warn(`[${service}] the hard barrier is off`);
  return gate;
}
