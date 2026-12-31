import { createPrivateKey, createPublicKey, sign, type KeyObject } from "node:crypto";
import { closeSync, constants, fstatSync, openSync, readFileSync } from "node:fs";
import { checkDocument, ConfigurationInvalid, fromBase64, kidOf, toBase64, type AuthorizationDocument } from "shared-auth";

/** DER header of an Ed25519 private key; the 32 bytes of the key follow it. */
const PKCS8_ED25519 = Buffer.from("302e020100300506032b657004220420", "hex");

export interface Sealed {
  readonly kid: string;
  readonly payload: string;
  readonly signature: string;
}

/** The office's own key. Only this service has it; the others check seals with the public one. */
export class SigningKey {
  readonly kid: string;
  readonly #key: KeyObject;

  constructor(text: string) {
    const raw = fromBase64(text.trim());
    if (raw === null || raw.length !== 32) throw new ConfigurationInvalid("The office's key must be 32 bytes in base64");
    this.#key = createPrivateKey({ key: Buffer.concat([PKCS8_ED25519, raw]), format: "der", type: "pkcs8" });
    this.kid = kidOf(Buffer.from(createPublicKey(this.#key).export({ format: "jwk" }).x!, "base64url"));
  }

  static read(path: string): SigningKey {
    const descriptor = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW);
    try {
      if ((fstatSync(descriptor).mode & 0o077) !== 0) throw new ConfigurationInvalid(`${path}: readable by others`);
      return new SigningKey(readFileSync(descriptor, "utf8"));
    } finally {
      closeSync(descriptor);
    }
  }

  sign(message: Uint8Array): string {
    return toBase64(sign(null, message, this.#key));
  }

  seal(document: AuthorizationDocument): Sealed {
    const payload = Buffer.from(JSON.stringify(checkDocument("authorization", document)));
    return { kid: this.kid, payload: toBase64(payload), signature: this.sign(Buffer.concat([Buffer.from("agents-system:authorization:v1\n"), payload])) };
  }
}
