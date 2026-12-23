// Show the version number from manifest.json, so it only has to be
// changed in one place when a new version comes out.
document.getElementById('version').textContent = 'v' + chrome.runtime.getManifest().version;

// Say whether the player list has downloaded, so it's easy to tell why
// links might be missing. Updates by itself if the list arrives while
// the popup is open.
function showStatus(playerMap) {
    const count = Object.keys(playerMap || {}).length;
    document.getElementById('status').textContent = count
        ? `Ready: ${count.toLocaleString()} players loaded.`
        : 'Downloading the player list. If this message stays for more than a few minutes, check your internet connection.';
}

chrome.storage.local.get('playerMap', (result) => showStatus(result.playerMap));
chrome.storage.onChanged.addListener((changes, namespace) => {
    if (namespace === 'local' && changes.playerMap) showStatus(changes.playerMap.newValue);
});
