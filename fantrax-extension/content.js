let playerMap = {};
let nameMap = {};
let isLoaded = false;
let observer = null;

// ------------------------------------------------------------
// 1. DATA LOADING
// ------------------------------------------------------------
// Fetch the latest player map from chrome.storage.local memory.
// Only the Fantrax ID list is stored. We build the name lookup
// (used when a link has no Fantrax ID) here from that same list.
function setPlayerData(map) {
    playerMap = map || {};
    nameMap = {};
    for (const player of Object.values(playerMap)) {
        if (!player.name) continue;
        const lowerName = player.name.toLowerCase();
        (nameMap[lowerName] = nameMap[lowerName] || []).push(player);
    }
    isLoaded = true;
}

console.log('Fantrax Linker: Requesting player map from storage...');
chrome.storage.local.get('playerMap', (result) => {
    if (result.playerMap) {
        setPlayerData(result.playerMap);
        console.log('Fantrax Linker: Data loaded (' + Object.keys(playerMap).length + ' players)');
        init();
    } else {
        console.warn('Fantrax Linker: No player map found in storage. Ensure the background script has fetched the data.');
    }
});

// Watch for data updates in the background without needing to refresh.
// This also covers the first install, when the page can load before the
// data has finished downloading.
chrome.storage.onChanged.addListener((changes, namespace) => {
    if (namespace === 'local' && changes.playerMap && changes.playerMap.newValue) {
        setPlayerData(changes.playerMap.newValue);
        init();
    }
});

// ------------------------------------------------------------
// 2. PAGE OBSERVER (Monitoring for changes)
// ------------------------------------------------------------
// Because Fantrax frequently updates the screen without fully
// refreshing the page (like when you switch tabs or change views),
// we use a "MutationObserver". This tool constantly watches the 
// webpage for any new elements appearing, and runs our link 
// injection logic again whenever the screen shifts.
function init() {
    // Only start one watcher, even if data loads more than once
    if (!observer) {
        observer = new MutationObserver(scheduleProcessPage);
        observer.observe(document.body, {
            childList: true,
            subtree: true,
            attributes: true, 
            attributeFilter: ['style', 'href'] // Watch for ID shifts in headshots or links
        });
    }

    processPage();
}

// Fantrax changes the page constantly (hover effects, spinners,
// animations). Instead of rescanning every player on each tiny
// change, we wait a moment so a burst of changes is handled by a
// single scan. The wait is short enough that links still appear
// right away to the eye.
const SCAN_DELAY_MS = 150;
let scanTimer = null;

function scheduleProcessPage() {
    if (scanTimer) return; // a scan is already on the way
    scanTimer = setTimeout(() => {
        scanTimer = null;
        processPage();
    }, SCAN_DELAY_MS);
}

// ------------------------------------------------------------
// 3. FINDING PLAYERS
// ------------------------------------------------------------
// Disambiguate players with the same name by scanning surrounding text for team or position
function findBestCandidate(candidates, textContent) {
    if (!candidates) return null;
    if (!Array.isArray(candidates)) return candidates; // Fallback for old single-object storage
    if (candidates.length === 0) return null;
    if (candidates.length === 1) return candidates[0];

    const text = (textContent || '').toUpperCase();
    
    const teamAliases = {
        'CWS': ['CWS', 'CHW'],
        'CHW': ['CWS', 'CHW'],
        'ARI': ['ARI', 'AZ'],
        'AZ': ['ARI', 'AZ'],
        'TB': ['TB', 'TBR'],
        'TBR': ['TB', 'TBR'],
        'WSH': ['WSH', 'WSN', 'WAS'],
        'WSN': ['WSH', 'WSN', 'WAS'],
        'WAS': ['WSH', 'WSN', 'WAS']
    };

    // Filter by team match in text
    let matchedCandidates = [];
    for (const c of candidates) {
        if (!c.team) continue;
        const cTeam = c.team.toUpperCase();
        const aliases = teamAliases[cTeam] || [cTeam];
        const hasTeam = aliases.some(alias => {
            const regex = new RegExp(`\\b${alias}\\b`, 'i');
            return regex.test(text);
        });
        if (hasTeam) {
            matchedCandidates.push(c);
        }
    }

    if (matchedCandidates.length === 1) {
        return matchedCandidates[0];
    } else if (matchedCandidates.length > 1) {
        candidates = matchedCandidates;
    }

    // Filter by position match in text
    matchedCandidates = [];
    for (const c of candidates) {
        if (!c.position) continue;
        const cPos = c.position.toUpperCase();
        const positions = cPos.split('/').map(p => p.trim());
        const hasPos = positions.some(pos => {
            const regex = new RegExp(`\\b${pos}\\b`, 'i');
            return regex.test(text);
        });
        if (hasPos) {
            matchedCandidates.push(c);
        }
    }

    if (matchedCandidates.length === 1) {
        return matchedCandidates[0];
    }

    return candidates[0];
}

// This function searches the page for specific HTML tags and 
// class names that Fantrax uses to display player names.
function processPage() {
    if (!isLoaded) return;

    // 1. Process Scorer blocks (Main Roster Table)
    // Fantrax reuses these elements when you change filters, so we 
    // must check the player ID inside them every time.
    const scorers = document.querySelectorAll('scorer');
    scorers.forEach(scorer => {
        const nameLink = scorer.querySelector('.scorer__info__name a');
        if (!nameLink) return;

        // Find the current player ID from the headshot image style
        let fantraxId = null;
        const figure = scorer.querySelector('figure.scorer__image');
        if (figure) {
            const style = figure.getAttribute('style') || '';
            const idMatch = style.match(/hs([a-z0-9]+)_/i);
            if (idMatch) fantraxId = idMatch[1].toLowerCase();
        }

        const playerName = nameLink.textContent.trim().toLowerCase();
        const trackingKey = fantraxId || playerName;

        // If this block is already showing the correct player's links, skip it
        if (scorer.dataset.fantraxId === trackingKey) return;

        // Otherwise (it's new or the player changed), remove any old links tray
        const oldLinks = scorer.querySelector('.fantrax-linker-links');
        if (oldLinks) oldLinks.remove();

        // Find data for the player currently in this row
        let playerData = null;
        if (fantraxId) {
            playerData = playerMap[fantraxId];
        } else if (nameMap[playerName]) {
            playerData = findBestCandidate(nameMap[playerName], scorer.textContent);
        }
        
        if (playerData) {
            injectLinks(nameLink, playerData);
        }
        
        // Mark as processed for THIS player. If the player changes, 
        // this ID will no longer match and we will refresh the links.
        scorer.dataset.fantraxId = trackingKey;
    });

    // 2. Process standalone player links (Popups and other areas)
    const playerLinks = document.querySelectorAll('a[href*="playerProfile.go"], a[href*="/player/"]');
    playerLinks.forEach(link => {
        // Skip links that are actually our own injected icons
        if (link.classList.contains('fantrax-linker-circle')) return;

        // Skip the name link in roster rows. Part 1 above already
        // handles it, and doing it again would rebuild its button.
        if (link.closest('scorer .scorer__info__name')) return;

        let fantraxId = null;
        const href = link.href.toLowerCase();

        const idMatch = href.match(/[f]?pid=([a-z0-9]+)/i);
        if (idMatch) {
            fantraxId = idMatch[1];
        } else if (href.includes('/player/')) {
            const parts = href.split('/');
            const idx = parts.findIndex(p => p === 'player');
            if (idx !== -1 && parts[idx + 1]) {
                fantraxId = parts[idx + 1].split(';')[0].split('?')[0];
            }
        }

        const playerName = link.textContent.trim().toLowerCase();
        const trackingKey = (fantraxId || playerName) + href;

        // Skip if already processed for this specific link state
        if (link.dataset.fantraxId === trackingKey) return;

        // Cleanup sibling if it was our links tray
        const next = link.nextElementSibling;
        if (next && next.classList.contains('fantrax-linker-links')) {
            next.remove();
        }

        let playerData = null;
        if (fantraxId) {
            playerData = playerMap[fantraxId];
        } else if (nameMap[playerName]) {
            playerData = findBestCandidate(nameMap[playerName], link.parentElement ? link.parentElement.textContent : '');
        }
        if (playerData) {
            injectLinks(link, playerData);
        }

        link.dataset.fantraxId = trackingKey;
    });
}

// ------------------------------------------------------------
// 4. INJECTING UI LINKS
// ------------------------------------------------------------
// This builds the actual clickable diamond/circle icons and physical
// HTML tags, and pushes them directly into the Fantrax webpage UI.
function injectLinks(element, data) {
    // One button per player is enough. Fantrax sometimes links the same
    // player twice in one spot (photo and name), so skip the repeat, but
    // let different players in the same line each get their own button.
    const playerKey = data.mlbam || data.fg || data.name;
    const nearby = element.parentElement.querySelectorAll('.fantrax-linker-links');
    if ([...nearby].some(links => links.dataset.player === playerKey)) return;
    
    // Create our wrapper span. It shows one small link button, and
    // hovering it pops out a menu with the site logos. Keeping just
    // the button next to the name stops long names from pushing the
    // logos over the Age column.
    const container = document.createElement('span');
    container.className = 'fantrax-linker-links';
    container.dataset.player = playerKey;

    const trigger = document.createElement('span');
    trigger.className = 'fantrax-linker-trigger';
    trigger.tabIndex = 0; // lets keyboard users open the menu too
    trigger.title = 'Player links';
    container.appendChild(trigger);

    const menu = document.createElement('span');
    menu.className = 'fantrax-linker-menu';

    // Build the Fangraphs Link (Green Square Logo)
    // A real Fangraphs ID is digits (MLB players) or "sa" + digits
    // (prospects). If we don't have one, open a Fangraphs search for the
    // player's name instead of a broken player page.
    const hasFgId = data.fg && /^(sa)?\d+$/.test(data.fg);
    if (hasFgId || data.name) {
        const fgLink = document.createElement('a');
        if (hasFgId) {
            const slug = data.name ? data.name.toLowerCase().replace(/[^a-z0-9]/g, '-') : 'player';
            fgLink.href = `https://www.fangraphs.com/players/${slug}/${data.fg}/stats`;
            fgLink.title = 'View on Fangraphs';
        } else {
            fgLink.href = `https://www.fangraphs.com/search?q=${encodeURIComponent(data.name)}`;
            fgLink.title = 'Search Fangraphs';
        }
        fgLink.target = '_blank';
        fgLink.className = 'fantrax-linker-circle fantrax-linker-fangraphs';
        menu.appendChild(fgLink);
    }

    // Build the Baseball Savant Link (Teal MLB Logo)
    if (data.mlbam) {
        const savantLink = document.createElement('a');
        savantLink.href = `https://baseballsavant.mlb.com/savant-player/${data.mlbam}`;
        savantLink.target = '_blank';
        savantLink.title = 'View on Baseball Savant';
        savantLink.className = 'fantrax-linker-circle fantrax-linker-savant';
        menu.appendChild(savantLink);
    }

    // Build the Baseball-Reference Link (Red Pennant)
    // BBRef's own redirect takes the MLB ID. It opens the MLB page for
    // major leaguers and the minor league "register" page for prospects.
    if (data.mlbam) {
        const bbrefLink = document.createElement('a');
        bbrefLink.href = `https://www.baseball-reference.com/redirect.fcgi?player=1&mlb_ID=${data.mlbam}`;
        bbrefLink.target = '_blank';
        bbrefLink.title = 'View on Baseball-Reference';
        bbrefLink.className = 'fantrax-linker-circle fantrax-linker-bbref';
        menu.appendChild(bbrefLink);
    }

    // Build the Prospect Savant Link (the "PS" baseball)
    // Prospect Savant only has minor league stats, so we only show it
    // for players who still have rookie eligibility. The player list
    // marks those players, and the site uses the same MLB ID.
    if (data.mlbam && data.rookie) {
        const psLink = document.createElement('a');
        psLink.href = `https://prospectsavant.com/player/${data.mlbam}`;
        psLink.target = '_blank';
        psLink.title = 'View on Prospect Savant';
        psLink.className = 'fantrax-linker-circle fantrax-linker-prospectsavant';
        menu.appendChild(psLink);
    }

    // No IDs means no links, so don't show an empty button
    if (!menu.hasChildNodes()) return;
    container.appendChild(menu);

    // Insert the container directly AFTER the name link
    element.insertAdjacentElement('afterend', container);
}
