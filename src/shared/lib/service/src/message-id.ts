import { OperationError } from "./errors.ts";

/** Without a colon, which parts the sender from the number in the id of a letter. */
const MESSAGE_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

/** The number a sender gives to a message, so that the same one sent again is known. */
export function checkMessageId(number: string): void {
  if (!MESSAGE_ID.test(number)) {
    throw new OperationError("BAD_VALUE", "Numer wiadomości może mieć do 64 znaków: litery bez ogonków, cyfry, kropki, podkreślenia i myślniki, a na początku literę albo cyfrę");
  }
}
