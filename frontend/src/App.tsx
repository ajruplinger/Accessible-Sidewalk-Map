/** Show a small accessible shell while the map and planner are built in W1. */
export default function App() {
  return (
    <main className="app-shell">
      <header className="app-header">
        <p className="eyebrow">UW–Madison · Downtown</p>
        <h1>Accessible Sidewalk Map</h1>
        <p>Plan a walking route with the accessibility details that matter to you.</p>
      </header>
      <section className="map-placeholder" aria-labelledby="map-title">
        <div className="map-card">
          <span className="map-pin" aria-hidden="true">●</span>
          <h2 id="map-title">Your map will appear here</h2>
          <p>Route planning and sidewalk details are coming next.</p>
        </div>
      </section>
      <footer>Accessibility data can be incomplete. Check conditions along your route.</footer>
    </main>
  );
}
