[out:json][timeout:180];
(
  way["highway"~"^(footway|pedestrian|path|steps|living_street|residential|service|unclassified|tertiary|secondary|primary)$"]
     ["foot"!="no"]["access"!="private"]
     (43.060,-89.430,43.085,-89.375);
);
(._;>;);
out body;
