# ADR 0001 - Process a clause that not a class in prerequisite

Date: 09/14/2026
Status: Accepted

## Context

A string prerequisite in catalog have some clauses that didn't map to any classes:
"Prerequisite: Appropriate Math Placement; or one of the following:
MATH 117, MATH 118, MATH 1004, or MATH 1006 with a grade of C- or better."

    "Prerequisite: CSC 2200. Prerequisite: Consent of instructor."

    "Prerequisite: Junior standing; completion of GE Area 1..."

The depth score calculated by recursive on AND/OR tree, with AND get max and OR get min. Clauses that not the actual class doesn't have a natural depth score, so we have to assign them a value.

Figured out that this is not a small detail. If I assign clause `consent of instructor`depth = 0 and see that as a normal node in OR tree, the min function will always choose it, and every classes have that clause will have depth go down to 1. For a lot of classes in catalog, the graph will be plane, because critical path is disappear, dominatr tree is empty. The program is not crash, but it will return a valid integer and the graph still drawable, and this is silently wrong.

## Some options that I considered

1. Remove all the clauses that not actual classes, it's simple but junior standing and unit threshold are time constraint, if I choose to remove it then the critical path will be estimated by the system, and it will be missing. I decided not choosing this.
2. Modeling all of them to the same node leaf, and have depth = 0. This is the trap that I explain in the beginning, so I also decided not choosing this
3. Separate to some kind of node leaf, each have their kind of rules, kind of complicated, all downstream functions have to know how to handle each kind, but I think this is the only way to solve this. So I decided choose this.

## Decision

Parse clauses that not a actual class to 3 different kind of node:
| Kind | Example | Handle | Reason |
| 'CONSENT' | Consent of instructor | Parse, save, and eliminate of min() function | It's not the way student usually choose, so treat it as normal clause is wrong |
| 'PLACEMENT' | Appropriate Math Placement | Set depth = 0, and use min() function normally | Usually first year student choose this, so still keep the depth = 0 |
| 'STANDING' | Junior standing | Convert to unit threshold and divide unit each semester | Time constrain is true so it's able to calculate |

Convert 'STANDING' in semester catalog:
freshman 0-29 unit | sophomore 30-59 | junior 60-89 | senior 90+
Recommend 15 unit/semester
junior standing -> 60 unit -> 4 semester
senior standing -> 90 unit -> 6 semester

## Consequences

Positive: the depth of graph reflect the actual path of student actually go, the standing constraint become the real number instead of fabricated parameter
Negative: 'CONSENT' is eliminated of min meaning that with some of classes that consent is the only way to take the class, the depth of model will say it's higher than normal.
Convert 'STANDING' depend on threshold 15 unit per semester. Students have more difficult class will achieve standing earlier, and see this is a configurable parameter, not a hard constant.
