# Accessibility rules

This explains every routing rule in
[`backend/app/routing/edge_cost.py`](../backend/app/routing/edge_cost.py): what it does, why, and
where it can be wrong. The tests are in
[`test_edge_cost.py`](../backend/tests/unit/routing/test_edge_cost.py).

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
| Crossing with a raised curb | blocked | "a raised curb with no ramp" |
| Crossing, both curbs unknown | ×1.5 | "curb ramp unknown" |
| Crossing, one curb passable and one unknown | no penalty | "curb ramp unknown" |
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
pedestrian actually has to get down to the street and back up. The router looks at the `kerb` tag
on the two points at the ends of the edge.

| `kerb` value | Treated as |
|---|---|
| `raised` | impassable |
| `lowered`, `flush`, `no`, `rolled` | passable |
| missing, `yes`, or anything else | unknown |

- **A raised curb blocks**, whatever is on the other side. There is no ramp to use.
- **Both unknown: ×1.5 and a warning.** Blocking would cut off much of the city, since most curbs
  are not tagged. A mild penalty prefers a crossing that is known to be better.
- **One passable, one unknown: warning only.** A ramp on one side suggests the crossing was built
  with ramps, but it is not proof, so the warning stays.

**Limits**
- **The unknown-curb warning appears far more often than the data justifies.** The import cuts ways
  at every curb point and every `highway=crossing` point. A crossing with a lowered curb on each
  side therefore becomes several edges, and most of them have a curb at only one end. The other
  end is a plain point with no `kerb` tag, so the edge warns. In one import on 2026-12-30, 631 of
  the 639 crossing ways that had at least two passable curb points (and no raised one) still
  showed the warning. So "curb ramp unknown" often does not mean the ramps are unmapped.
- In the same import, only 18 of 3,126 crossing edges had both ends known passable, 1,488 had one
  unknown end, 1,602 had both unknown and 18 were blocked by a raised curb.
- The ×1.5 is weak on a short edge: on 10 m it adds only 5 m, so a route seldom detours for it.
- A raised curb that is not on a crossing edge is ignored.
- `rolled` curbs count as passable, although some wheelchair users cannot manage them.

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

- **Barriers.** Gates, bollards and similar points are stored in the database but no rule reads
  them, so a route can pass through a closed gate.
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
