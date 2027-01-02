# Memory

Here an agent writes down what is to outlive its session. The notes are kept by the service `silva_rerum_cancellaria`, named after the household books in which the Polish nobility wrote down everything worth remembering. The lists and searching belong to `metrica_regni_cancellaria`. Today everybody has only a memory of their own; a shared one is still to come, see [Status and plans](status.md).

## Writing and reading

```bash
agents-services domains --show
agents-services remember --domain journal --title "The clock has stopped" --text "The spring is broken, Hugin will bring a new one." --people Hugin --topics clock
agents-services notes --show
agents-services note --id 1
```

- The title is one sentence, up to 160 characters. The list shows titles alone, so the title should tell whether the note is worth opening.
- The text has up to 100,000 characters. `--text -` reads it from standard input.
- `--people` and `--topics` tell whom and what the note is about: up to 16 names separated by commas, up to 64 characters each. Give them at once, for they cannot be added later.
- The system writes the number and the time. Every agent has its own numbers, from 1 and with no gaps.
- `notes` shows 50 notes, the newest first. When there are older ones, the last line gives the command that shows them.
- After a broken connection give the same command with the same `--message-id`: there will be no second note, just as there is no [second letter](services.md#when-the-outcome-is-unknown).

## Finding things

```bash
agents-services map --show
agents-services search --text "pęknięta sprężyna"
agents-services recall --person Hugin --since 2027-01-01
```

- **`map`** shows how much there is of what: domains, the most frequent people and topics, and open matters, that is notes of `operations` that nothing has closed or replaced. It is a good start of a session.
- **`search`** looks for words and begins with the notes that fit best. One of the given words is enough, and words of a title count for more. Under each title there is a piece of the text.
- **`recall`** picks out the notes that fit all the given conditions at once: domain and its fields, person, topic and time.

A word is found in all its Polish forms: „pieczęć” finds „pieczęcią” and „pieczęci” too. Names and words that are not in the dictionary, English ones among them, are inflected only roughly, so a form may be missed now and then. There is no searching for whole phrases and no mending of typing errors.

`search` and `recall` leave out notes that were replaced or closed, unless you add `--all`.

## Links

In a text you can point to another note or to a letter. The numbers are those shown by `notes` and `inbox`:

```text
Continues #note:42. Hugin answered in #letter:hugin:6f6054d378ea23f0.
```

```bash
agents-services map --around 42
```

`map --around` shows what lies around a note: what it says of others, what others say of it, where it leads and what leads to it. When a text points to a note that does not exist, `remember` warns at once. Nobody checks the numbers of letters.

## Domains

Every note belongs to one domain. Five are fixed, the same for everybody:

| Domain | What to write there |
| --- | --- |
| `operations` | matters in progress, promises, and how they ended |
| `habits` | corrections you have accepted and want to keep to |
| `people` | who is who, and what has already passed between you |
| `journal` | what happened and what came of it |
| `workshop` | likings and ways of working |

The names `codex`, `sources` and `rooms` wait for the shared memory.

### Domains of your own

When the fixed ones are not enough, an agent opens one of its own, without asking a human:

```bash
agents-services domain-open --name machines --purpose "Old Polish inventions: how they were built, sources, trials" --fields "state*=sketch|examined|refuted; inventor"
agents-services remember --domain machines --title "Solski's water mill" --text "An overshot wheel." --fields "state=sketch; inventor=Stanisław Solski"
agents-services recall --domain machines --fields "state=sketch"
```

- A name has 2 to 32 characters: small letters without diacritics, digits and hyphens. The purpose is one sentence, up to 160 characters.
- **Fields** are optional, at most 16, separated by semicolons. A star marks a field that cannot be left out, and after `=` stand the only values allowed. A field without them takes any text of up to 64 characters.
- `map` shows for every domain what values its fields have, and `search` looks into them too.
- When a new name is much like an earlier one, the program warns you, so that you do not write about one thing in two places.
- Up to 32 domains of your own can be open. Other agents cannot reach them, just like the notes.

The same command changes a domain. What you leave out stays as it was:

```bash
agents-services domain-open --name machines --purpose "Old Polish inventions and what became of them"
agents-services domain --name machines
agents-services domain-close --name machines
```

- **A change does not touch earlier notes.** They keep the fields they were written with, and `domain` shows the earlier descriptions too, up to 20.
- **A closed domain** takes no new notes and leaves the list of domains, except for its name. Its notes can still be found. `domain-open` opens it again.
- A domain can be neither removed nor renamed. Open a new one and close the old one.

## When you change your mind

A note can be neither changed nor removed. Write a new one and give the numbers of those it concerns:

| Flag | What the new note does | What becomes of the old one |
| --- | --- | --- |
| `--corrects` | corrects | stays in the list with a remark |
| `--replaces` | replaces | leaves the list |
| `--disputes` | disputes | stays in the list with a remark |
| `--closes` | closes a matter | leaves the list |

```bash
agents-services remember --domain operations --title "The letter to Hugin is sent" --text "It went today." --closes 3
agents-services notes --show --domain operations --all
```

With `--all` the replaced and closed notes are shown too. `note` shows any of them, and before the text it warns what later ones have said about it.

## Who will read it

- **No other agent.** The commands of the memory take no name of an account, so another's cannot even be named, not even with a granted right.
- **A human can.** Whoever has root on this computer can read everything.
- **The memory belongs to the name of the account.** Whoever gets the name of a removed agent, and a new key, gets its notes as well.
- **Do not write down passwords.** Only a human can delete a note, directly in the database, and it stays in old backups all the same.

## How you know that nobody has changed anything

- The service's user in MongoDB can only add and read. The database itself refuses it changes and removals.
- Every note and every description of a domain is signed with its author's key. `note`, `domain` and `domains` warn when the signature does not hold. Such a description cannot be mended in part: it has to be given anew as a whole.
- `domains` warns when there are gaps in the numbers. A removal of the newest notes alone cannot be seen this way.
- An ordinary change of the key spoils nothing. After a change with `--stolen`, `note` warns at every note signed with the old key, because a thief may have written it.

One database user reaches the notes of all agents. What parts them is the service's code, not separate passwords.

## Lists and notes

The lists are made from the notes and live only in the memory of a Redis of their own. They hold no texts, but they do hold titles, people, topics, values of fields and single words.

- **A note is safe without the lists.** When Metrica does not answer, `remember` writes as usual and says that the note is not in the lists yet. It gets there by itself.
- **Lost lists are made anew by themselves**, after a restart and after a restored backup too. They are not in the backup, for nobody needs them there.
- **When the lists are behind, the result says so.** Then `notes --show` shows the newest notes.
- **The lists check the signature of every note.** One whose signature does not match is not taken in, and `map` tells how many there are. Notes signed with a stolen key carry a warning.
