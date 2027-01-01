import { Gate, OfficeFiles } from "shared-auth";

/** The office's directories, mounted into every service (docker-compose.yml). */
export function officeFiles(): OfficeFiles {
  return new OfficeFiles({
    publicDirectory: process.env.OFFICE_PUBLIC_DIR ?? "/office/public",
    registryDirectory: process.env.OFFICE_REGISTRY_DIR ?? "/office/registry",
  });
}

export function createGate(service: string, files: OfficeFiles = officeFiles()): Gate {
  const gate = new Gate(service, files);
  if (!gate.hasHardBarrier) console.warn(`[${service}] the hard barrier is off`);
  return gate;
}
