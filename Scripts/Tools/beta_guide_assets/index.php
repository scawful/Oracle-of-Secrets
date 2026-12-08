<?php
$title = "Oracle of Secrets Guide -";
$css_v = @filemtime(__DIR__ . '/guide.css') ?: time();
$js_v = @filemtime(__DIR__ . '/guide.js') ?: time();
$data_v = @filemtime(__DIR__ . '/guide-data.json') ?: time();
?>
<?php include('../../lib/header.php'); ?>

<link rel="stylesheet" href="guide.css?v=<?php echo $css_v; ?>">

<div class="oos-guide" id="guide-app" data-v="<?php echo $data_v; ?>">
  <div class="g-bar">
    <div class="g-tabs" role="tablist" aria-label="Guide sections">
      <button type="button" class="g-tab active" role="tab" aria-selected="true" data-tab="walkthrough">Walkthrough &amp; Map</button>
      <button type="button" class="g-tab" role="tab" aria-selected="false" data-tab="items">Items &amp; Quests</button>
    </div>

    <div class="g-controls">
      <label class="g-field">
        <span>Progress</span>
        <select id="progress-select"></select>
      </label>
      <label class="g-check">
        <input type="checkbox" id="show-all-spoilers">
        <span>Show all spoilers</span>
      </label>
      <button type="button" class="g-link-btn" id="reset-progress">Reset</button>
    </div>
  </div>

  <div id="load-error" class="g-error hidden" role="alert"></div>

  <!-- WALKTHROUGH + INTEGRATED OVERWORLD ROUTE MAP -->
  <section id="panel-walkthrough" class="g-panel active" role="tabpanel">
    <div class="g-map-section">
      <div class="g-map-head">
        <div class="g-world-tabs" id="world-tabs" role="group" aria-label="World"></div>
        <div class="g-zoom">
          <button type="button" class="g-btn" id="zoom-out" title="Zoom out">−</button>
          <button type="button" class="g-btn" id="zoom-fit" title="Fit to view">Fit</button>
          <button type="button" class="g-btn" id="zoom-in" title="Zoom in">+</button>
        </div>
      </div>

      <div class="g-map-layers" id="map-layers" aria-label="Map overlays"></div>

      <div class="g-map-frame">
        <div class="g-map-viewport" id="map-viewport" tabindex="0" aria-label="Interactive overworld map">
          <div class="g-map-stage" id="map-stage"></div>
          <div class="g-map-veil hidden" id="map-veil">
            <div class="g-veil-inner">
              <p id="veil-title" class="g-veil-title"></p>
              <p id="veil-desc" class="g-muted"></p>
              <button type="button" class="g-btn g-btn-accent" id="veil-reveal-btn">Reveal map</button>
            </div>
          </div>
        </div>
        <div class="g-world-prompt hidden" id="world-prompt" role="region" aria-label="Chapter world switcher"></div>
        <div class="g-map-status" id="map-status"></div>
      </div>
    </div>

    <div id="beats-list" class="g-chapters"></div>
  </section>

  <!-- ITEMS & QUESTS -->
  <section id="panel-items" class="g-panel" role="tabpanel" hidden>
    <div class="g-items-bar">
      <input id="item-search" type="search" placeholder="Filter items, songs, masks…">
      <div class="g-kind-filters" id="kind-filters"></div>
      <label class="g-check">
        <input type="checkbox" id="show-future-names">
        <span>Show future item names</span>
      </label>
    </div>
    <div id="items-stats" class="g-muted g-stats"></div>
    <div id="items-list" class="g-item-list"></div>
  </section>

  <div class="g-foot">
    <span id="sync-meta"></span>
    <span>
      <a href="/oracle/">Back to Oracle of Secrets</a> ·
      <a href="https://discord.gg/HadSbwCt78" target="_blank" rel="noopener">Report a bug on Discord</a>
    </span>
  </div>
</div>

<script src="guide.js?v=<?php echo $js_v; ?>" defer></script>

<?php include('../../lib/footer.php'); ?>
