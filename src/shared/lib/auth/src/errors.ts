/** A document or a request was refused; code is one of the contract's codes. */
export class Refused extends Error {
  readonly code: string;

  constructor(code: string, message = "") {
    super(message || code);
    this.name = "Refused";
    this.code = code;
  }
}

/** The server's rules or key registry are wrong: the service must not start. */
export class ConfigurationInvalid extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ConfigurationInvalid";
  }
}
