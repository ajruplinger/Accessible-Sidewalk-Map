# Accessibility rules

This explains every routing rule in
[`backend/app/routing/edge_cost.py`](../backend/app/routing/edge_cost.py): what it does, why, and
where it can be wrong. Curbs are judged per whole crossing by
[`crossings.py`](../backend/app/routing/crossings.py). The tests are in
[`test_edge_cost.py`](../backend/tests/unit/routing/test_edge_cost.py) and
[`test_crossings.py`](../backend/tests/unit/routing/test_crossings.py).

**The rules only know what OpenStreetMap says.** A missing tag usually means "assume it is fine",
so a route with no warnings is not a promise that the way is accessible.

## How a rule works

The network is made of **edges**: short pieces of sidewalk, path, crossing or street. For each edge
and each traveler profile, a rule can do two things:

- **Block** it. The router never uses a blocked edge.
- **Penalize** it by a factor. The router treats the edge as `length × factor` meters long, so a
  100 m gravel path at ×3.0 competes with 300 m of pavement.

Factors multiply: an unpaved, 6% slope is ×3.0 × ×2.0 = ×6.0. No factor is ever below 1.0, because
the A* search assumes that no path costs less than its straight-line distance
(see [architecture.md](architecture.md#why-a-finds-the-cheapest-route)).

The same function, `assess`, drives three things, so they cannot disagree:

| Where | What you see |
|---|---|
| Routing | Which way the route goes |
| Route summary | The warnings listed under the distance and time |
| Network layer | `blocked` (red), `caution` (yellow: any penalty or warning) or `ok` (green) |

There are two profiles: **standard** (walking, 1.3 m/s) and **wheelchair** (1.0 m/s). Penalties
change which route is chosen, but not the reported distance or minutes: those use real length.

## Standard profile

Nothing is ever blocked and there are no warnings. Two small penalties steer walkers toward paved,
separate paths when the detour is short:

| Condition | Factor | Reason |
|---|---|---|
| Unpaved surface (same list as below) | ×1.2 | Pavement is a bit nicer to walk on |
| Street used as the walkway | ×1.1 | A separate sidewalk or path is preferred |

On the network layer these edges show as `caution` with no note explaining why.

## Wheelchair profile

| Condition | Effect | Message |
|---|---|---|
| Stairs | blocked | "stairs" |
| Tagged `wheelchair=no` | blocked | "a path marked not wheelchair accessible" |
| Crossing piece that touches a raised curb | blocked | "a raised curb with no ramp" |
| Whole crossing with no curb known to be passable | ×1.5 | "curb ramp unknown" |
| Whole crossing with some curbs known passable, but not all | no penalty | "curb ramp unknown" |
| Whole crossing with every curb known and passable | no penalty | none |
| Unpaved surface | ×3.0 | "unpaved surface" |
| Incline over 8% | blocked | "an incline steeper than 8%" |
| Incline 5% to 8% | ×2.0 | "steep incline (5–8%)" |
| Street used as the walkway | ×1.3 | "no sidewalk mapped (walks along a road)" |

### Stairs

**Applies to** edges tagged `highway=steps`.

**Reason:** a wheelchair cannot use stairs.

**Limits**
- A staircase drawn in OpenStreetMap as an ordinary footway is not detected.
- A ramp recorded as a tag on the stairs (such as `ramp:wheelchair=yes`) is not read, so those
  stairs stay blocked. A ramp drawn as its own path works normally.
- Elevators and indoor passages are not imported, so the router cannot go up through a building.

### Marked not wheelchair accessible

**Applies to** ways tagged exactly `wheelchair=no`.

**Reason:** a mapper has said a wheelchair cannot use it.

**Limits**
- `wheelchair=limited` is ignored.
- The tag is read from ways only, not from points or buildings.
- Few ways carry it, so its absence says nothing.

### Curbs at crossings

Curb rules apply only to **crossings** (`footway=crossing`, or any `crossing` tag), where a
pedestrian actually has to get down to the street and back up.

| `kerb` value on a point | Treated as |
|---|---|
| `raised` | impassable |
| `lowered`, `flush`, `no`, `rolled` | passable |
| missing, `yes`, or anything else | unknown |

#### A crossing is judged as a whole

The import cuts a crossing wherever a road meets it or a curb is mapped, so one edge rarely
touches both curbs:

```
curb ---- road ---- curb        two edges, and each touches only one curb
```

When the server loads the graph, `mark_crossings` puts the pieces back together, looks at all
their curbs, and records one verdict on every piece. Edges belong to the same crossing when they
meet and either:

- come from the same OpenStreetMap way, or
- are the only two crossing pieces at that point, and no sidewalk or path joins there.

A crossing counts as **every curb passable** only if all of these hold:

1. No mapped curb on it is raised or of unknown height.
2. It has two passable curbs for each road point it crosses (four on a road drawn as two
   carriageways), and at least two when no road is recorded. A `kerb` tag on the road point itself
   does not count.
3. Every piece touches a passable curb, so the known curbs can't all be on one side.

If that fails but at least one curb is known passable, the crossing is **partly known**: a warning
and no penalty. If no curb is known passable, it costs ×1.5 and warns. Blocking unknown crossings
would cut off much of the city, so a mild penalty only prefers a better-known one.

A **raised curb blocks** every piece that touches it, whatever the rest of the crossing looks
like, so no route can pass over it.

#### Middle islands

A traffic island in the middle of a road has two curbs of its own. When OpenStreetMap says a
crossing has one (`crossing:island=yes`, on the crossing way or on its road point), the crossing
needs **four** passable curbs: two outer ones and two on the island. An island nobody has mapped
curbs for therefore still gives the warning, without extra cost. A single `yes` is enough, even if
the other tag says `no`.

Some mappers draw the crossing as two halves with a path across the island. Each half then needs
only its own two curbs. A half is recognized by a `footway=traffic_island` way at one end, or by
paths there that total at most 30 m and lead to another crossing.

**Limits**
- "Curb ramp unknown" means **at least one** curb of the crossing is not known to be passable. It
  does not mean there is no ramp. It is common: in one import on 2026-12-30, of 3,126 crossing
  edges, 1,199 had every curb passable, 511 were partly known, 1,398 had no passable curb recorded
  and 18 touched a raised curb.
- An island that is not tagged is invisible: two passable outer curbs can then read as fully known.
- Grouping pieces and spotting islands are rules of thumb. An unusually drawn crossing can be
  grouped wrongly. The 30 m limit was chosen from Madison's data.
- The ×1.5 is weak on a short crossing: on 10 m it adds only 5 m, so a route seldom detours.
- A raised curb that is not on a crossing edge is ignored.
- `rolled` curbs count as passable, although some wheelchair users cannot manage them.
- Island tags arrive with an import. Data imported before this rule needs `alembic upgrade head`
  and a new network import.

### Unpaved surface

**Applies to** `surface` values `gravel`, `dirt`, `grass`, `sand`, `unpaved`, `fine_gravel`,
`ground`, `earth`, `mud`, `pebblestone` and `woodchips`.

**Reason:** loose or soft ground is hard to push through. It is often possible, so it is penalized
heavily rather than blocked.

**Limits**
- An edge with no `surface` tag is treated as paved. Many edges have none.
- Other rough surfaces are not on the list, for example `compacted` and `stepping_stones`.
- Condition is not considered: cracked or heaved pavement looks the same as new concrete.

### Incline

**Applies to** the `incline` tag. Over 8% blocks. From 5% to 8% inclusive costs ×2.0.

**Reason:** the limits line up with US accessibility (ADA) guidance, which treats a walkway steeper
than 5% as a ramp and caps ramps at about 8.3% (1:12).

**What can be read**

| Tag value | Read as |
|---|---|
| `6%`, `-10 %`, `6` | that percentage (a bare number counts as percent) |
| `5°` | converted to percent with `tan`, about 8.7% |
| `up`, `down`, `yes` | ignored: no number |
| `1:12`, `5-8%` | ignored: **slopes written as ratios or ranges are not parsed** |

The sign is dropped, because going down a steep slope is also hard to control.

**Limits**
- There is **no elevation data**. An untagged hill is treated as flat, however steep it is.
- Numeric tags are rare. In one import on 2026-12-30, only 12 edges had a number (all `10%`),
  while 428 said just `up` or `down`.
- A ratio such as `1:20` or `1:8` is ignored even though it can be read by a person.
- One tag covers a whole way, so every edge cut from it gets the same value.
- Cross slope (sideways tilt) is not considered.

### Street used as the walkway

**Applies to** `highway` values `residential`, `service`, `unclassified`, `tertiary`,
`secondary`, `primary` and `living_street`.

**Reason:** the line in the data is the street itself, so using it means travelling on the road or
on a sidewalk that nobody has mapped.

**Limits**
- It is judged from the road type only. The `sidewalk=*` tag is not imported, so a street that is
  tagged as having sidewalks still gets the warning.
- ×1.3 is a preference, not a safety judgement. Traffic speed and volume are not considered.

## What is not considered at all

- **Barriers.** Gates, bollards and similar points are stored, but none of them blocks or
  penalizes a route, so a route can pass through a closed gate. The one use is that
  `barrier=kerb` marks a curb of unknown height at a crossing.
- Path width, surface smoothness, tactile paving, lighting and traffic signals.
- Snow, ice, construction and other temporary conditions.
- Building entrances. A route to a building ends at the network point nearest its center.
- Access limits other than the ones the import filters out (`foot=no` and `access=private`).

## "No wheelchair-accessible path found"

When no wheelchair route exists, the app finds the walking route and lists what blocks a
wheelchair **along that one route**
([`route_service.py`](../backend/app/services/route_service.py)). The message says "the only
connection uses …", but other walking connections may exist and be blocked for other reasons.

## Choosing the numbers

The factors (1.1 to 3.0) are judgment calls about how far someone would detour to avoid a
condition. They have not been tested with wheelchair users. They are named constants at the top of
`edge_cost.py`, so they are easy to change.
