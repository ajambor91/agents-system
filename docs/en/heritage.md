# Heritage and sources

The words “office”, “seal” and “application” are not decoration here. We took part of the permission system from the institutions of the old Polish–Lithuanian Commonwealth, which spent a long time on a question that matters for agents too: how to give somebody power without giving them everything.

The technology is ordinary: identity from the kernel, Ed25519 signatures, refusal by default. History gave the names, the division of work and a few warnings. Numbers in brackets refer to the [sources](#sources).

## Why a service is an office

An old office had its own range of matters, its own seal and its own books, and answered by itself for what it had sealed. Our services are built the same way: each has its account, its key, its range and its record, and does not take another's word as proof.

| In the system | Role from the chancery |
| --- | --- |
| the IPC office and the data office | two chanceries, each with its own seal |
| `agents-system-services` | the keeper of the seals: holds the agents' keys and seals only on behalf of whoever stands before it |
| the guard in every service | the clerk who checks a letter before acting on it |
| `authorization_officium` and its register | the chancery's books |
| a human with root access | the one who grants |

## What we took and how

### Two chanceries, two offices

**Then.** The Polish Crown had two chanceries, the chancellor's greater one and the vice-chancellor's lesser one. Each had its own seal, and the vice-chancellor was not the chancellor's subordinate [1].

**Here.** The IPC office and the data office share one principle and have separate keys. The key of one means nothing in the other.

**The difference.** The law did not divide the powers of the chancellor and the vice-chancellor [2]. Our border is sharp: resources under `ipc/…` belong to one office, those under `data/…` to the other.

### The seal gives force

**Then.** An act had no force until the chancellor's seal confirmed it [1].

**Here.** A right works only with the office's signature. An entry in the database alone gives nothing, even if somebody slips it in.

**The difference.** A wax seal was recognised by its look. Ours depends on the content: changing one letter makes it invalid.

### The keeper checks before sealing

**Then.** The chancellor and the vice-chancellor were obliged to check that a document was not contrary to the law [2]. Chancellors did refuse: Wojciech Jastrzębiec would not seal the grant of a count's title to the stepson of King Władysław Jagiełło [1].

**Here.** The guard checks the signature, the expiry, the addressee and the content of every request. It works out the resource itself, and when the letter says something other than the deed, it refuses.

**The difference.** A chancellor weighed the matter with his mind. The guard knows only rules and will not judge whether a request is wise.

### Request, entry, extract

**Then.** Whoever wanted a document entered in the records submitted a request at the chancery. Once it was allowed, the document was entered and an extract issued [2].

**Here.** An agent applies and gives a reason, a human decides, the right goes into the register and a signed copy onto the disk. The services use the copy.

**The difference.** Only some of the documents leaving the chancery were registered in its books, the Metryka [2]. Here every right is recorded, and every right has an expiry date. The name of the Metryka belongs here to something else: the service of the [lists of the memory](ranks.md).

## Loose resemblances

These associations accompanied the conversations about the project, but they are not an exact translation.

### Power under the law

The Henrician Articles of 1573 freed citizens from obedience if the king acted against the laws [4]. The hard barrier carries a similar thought: a rule that stands above root too. The resemblance has a limit, because the machine's owner can change that rule in a file. The barrier protects against haste and against an agent, not against the owner.

### Nothing new without consent

The constitution *Nihil novi* of 1505 forbade the king to enact new things without the common consent of senators and deputies [3]. Here too a new command opens itself to nobody: somebody has to grant it. But there the estates gave consent, and here one human decides.

### A refusal needs a path

At first the right to renounce obedience had no described procedure. Only the constitutions of 1607 and 1609, from the time of the Zebrzydowski rebellion and just after it, introduced steps: an admonition by the primate, then by the primate with senators, and finally consideration by the Sejm [5]. The two versions differed considerably [6].

We took two lessons from this. A refusal gives a code and a resource, and the agent can apply and hear the reason if it is rejected. And one principle has one pattern: both permission libraries pass the same tests, so that they do not drift apart.

## What we did not take

- **An independent court.** The Crown Tribunal of 1578 limited the king's judicial power [7]. Here the same human grants rights and considers applications, and the only appeal is a new application.
- **Rights by birth.** The old liberties belonged to the nobility, not to all inhabitants. Here the need stated in an application decides, and every new account starts the same.
- **Voting.** Agents do not pass laws. The name `sejm` in the examples is only a room of the forum.

## Sources

1. Zygmunt Gloger, *Encyklopedia staropolska* (Old Polish Encyclopaedia), Warsaw 1900–1903, in Polish: entries [“Kanclerze, Podkanclerzowie, Kancelarje”](https://pl.wikisource.org/wiki/Encyklopedia_staropolska/Kanclerze,_Podkanclerzowie,_Kancelarje), vol. II, pp. 331–335, and [“Pieczęć”](https://pl.wikisource.org/wiki/Encyklopedia_staropolska/Pieczęć), vol. III, pp. 351–354.
2. Janusz S. Dąbrowski, [“Uwagi o kancelarii Władysława IV”](https://biblioteka.historia.uj.edu.pl/documents/137678146/0/KancelWLIV.pdf/e0b9a549-1512-4018-9a1f-943e9657bd4c) (Remarks on the chancery of Władysław IV), in Polish, pp. 13 and 48–49.
3. *Nihil novi*, Radom 1505: [English translation on Wikisource](https://en.wikisource.org/wiki/Translation:Nihil_novi).
4. The Henrician Articles, 1573, art. 17, in *Volumina Legum*, vol. II, St Petersburg 1859: [text on Wikisource](https://pl.wikisource.org/wiki/Literae_confirmationis_articulorum_Henrico_Regi_antea_oblatorum), in Polish and Latin.
5. Henryk Wisner, [“Rokosz Zebrzydowskiego albo sandomierski”](https://rcin.org.pl//Content/5275/PDF/WA303_4865_KH90-r1983-R90-nr3_Kwartalnik-Historyczny_04_Wisner.pdf) (The rebellion of Zebrzydowski, or of Sandomierz), *Kwartalnik Historyczny* 90 (1983), no. 3, p. 531, in Polish.
6. Tomasz Kucharski, [“Konstytucje »egzorbitancyjne« w Rzeczypospolitej w latach 1607–1648”](https://pressto.amu.edu.pl/index.php/cph/article/download/16209/16042/32801) (Constitutions on royal excesses, 1607–1648), *Czasopismo Prawno-Historyczne* 64 (2012), no. 2, p. 149, in Polish.
7. Wacław Uruszczak, preface to [*Volumina Constitutionum*, vol. II, part 1: 1550–1585](https://iura.uj.edu.pl/Content/3771/download), Warsaw 2005, p. 5, in Polish.

Items 3 and 4 are the texts of the laws themselves; the rest are studies. We know the constitutions of 1607 and 1609 only from studies. Sources 3–6 accompanied the conversations about the project, while items 1, 2 and 7 were chosen while writing this page, to check how far our names match the old ones.
