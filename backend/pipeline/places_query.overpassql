[out:json][timeout:180];
(
  way["building"]["name"](43.060,-89.430,43.085,-89.375);
  relation["building"]["name"](43.060,-89.430,43.085,-89.375);
  // Open-air stadiums such as Camp Randall have no building tag. An object matching both
  // rules (Kohl Center) is still returned once, because ( ... ) is a set union.
  way["leisure"="stadium"]["name"](43.060,-89.430,43.085,-89.375);
  relation["leisure"="stadium"]["name"](43.060,-89.430,43.085,-89.375);
);
out center tags;
