const API = location.origin;
const AD_URL = "#";
let ws, playerId, roomId, state, pollTimer;
let adTimer = null;

const suitSym = { s: "♠", h: "♥", d: "♦", c: "♣" };
const suitColor = s => (s === "h" || s === "d") ? "red" : "";

function cardEl(c, faceDown) {
  const d = document.createElement("div");
  if (faceDown) { d.className = "card back"; return d; }
  d.className = "card " + suitColor(c[1]);
  d.innerHTML = `<span>${c[0]}</span><span>${suitSym[c[1]]}</span>`;
  return d;
}

function toast(msg, err) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "toast" + (err ? " error" : "");
  el.classList.remove("hidden");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add("hidden"), 2500);
}

function playSound(type) {
  if (!document.getElementById("soundToggle").checked) return;
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const o = ctx.createOscillator();
    const g = ctx.createGain();
    o.connect(g); g.connect(ctx.destination);
    o.frequency.value = type === "win" ? 520 : type === "turn" ? 440 : 330;
    g.gain.value = 0.05;
    o.start(); o.stop(ctx.currentTime + 0.08);
  } catch (_) {}
}

async function loadVariants() {
  const res = await fetch(API + "/api/variants");
  const data = await res.json();
  const sel = document.getElementById("variant");
  const filt = document.getElementById("filterVariant");
  const opts = data.map(v => `<option value="${v.id}">${v.name}</option>`).join("");
  sel.innerHTML = opts;
  filt.innerHTML = `<option value="">${t("filterAll")}</option>` + opts;
}

async function loadOpenRooms() {
  const res = await fetch(API + "/api/rooms/open");
  const data = await res.json();
  const el = document.getElementById("openRoomList");
  if (!data.length) { el.innerHTML = `<div class="room-item"><span class="info">${t("noRooms")}</span></div>`; return; }
  el.innerHTML = data.map(r => `
    <div class="room-item ${r.waiting ? "waiting" : ""}">
      <div class="info">
        <strong>${esc(r.name)}</strong>
        <span>${r.variant_name} · ${r.host_name || "—"} · ${r.id}</span>
        ${r.waiting ? `<span class="status-waiting">${t("waitingHost")}</span>` : ""}
      </div>
      <div>
        <span class="badge-count">${r.players}/${r.max_players}</span>
        <button class="btn primary sm btn-join" onclick="event.stopPropagation();joinOpenRoom('${r.id}')">${t("joinRoom")}</button>
      </div>
    </div>`).join("");
}

async function loadRooms() {
  const res = await fetch(API + "/api/rooms");
  const data = await res.json();
  const filter = document.getElementById("filterVariant").value;
  const list = filter ? data.filter(r => r.variant === filter) : data;
  const el = document.getElementById("roomList");
  if (!list.length) { el.innerHTML = `<div class="room-item"><span class="info">${t("noRooms")}</span></div>`; return; }
  el.innerHTML = list.map(r => `
    <div class="room-item" onclick="joinRoom('${r.id}', ${r.private})">
      <div class="info">
        <strong>${esc(r.name)} ${r.private ? "🔒" : ""}</strong>
        <span>${r.variant_name} · ${r.stage} · ${r.id}</span>
      </div>
      <span class="badge-count">${r.players}/9 ${t("players")}</span>
    </div>`).join("");
}

async function quickMatch() {
  const name = document.getElementById("playerName").value || "Player";
  const res = await fetch(API + "/api/matchmaking/quick", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ player_name: name, variant: document.getElementById("variant").value }),
  });
  await handleJoinResult(await res.json());
}

async function joinOpenRoom(id) {
  await joinRoom(id, false);
}

function showWaiting() {
  document.getElementById("waitingOverlay").classList.remove("hidden");
}

function hideWaiting() {
  document.getElementById("waitingOverlay").classList.add("hidden");
}

function cancelWait() {
  clearInterval(pollTimer);
  pollTimer = null;
  hideWaiting();
}

function pollJoinStatus(rid, reqId) {
  showWaiting();
  pollTimer = setInterval(async () => {
    const res = await fetch(`${API}/api/rooms/${rid}/join-status/${reqId}`);
    const data = await res.json();
    if (data.status === "accepted") {
      cancelWait();
      playerId = data.player_id;
      roomId = data.room_id;
      connectWs();
    } else if (data.status === "rejected" || data.status === "not_found") {
      cancelWait();
      toast(t("rejected"), true);
    }
  }, 1500);
}

async function handleJoinResult(data) {
  if (data.error) return toast(data.error, true);
  if (data.status === "pending") return pollJoinStatus(data.room_id, data.request_id);
  playerId = data.player_id;
  roomId = data.room_id;
  connectWs();
  if (data.auto_matched) toast(t("matched"));
}

function esc(s) { const d = document.createElement("div"); d.textContent = s; return d.innerHTML; }

async function createRoom() {
  const res = await fetch(API + "/api/rooms", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: document.getElementById("roomName").value,
      variant: document.getElementById("variant").value,
      small_blind: +document.getElementById("smallBlind").value,
      buy_in: +document.getElementById("buyIn").value,
      password: document.getElementById("roomPassword").value || null,
    }),
  });
  const data = await res.json();
  if (data.error) return toast(data.error, true);
  await joinRoom(data.id, !!document.getElementById("roomPassword").value, true);
}

async function joinById() {
  const id = document.getElementById("joinId").value.trim();
  if (id) await joinRoom(id, false);
}

async function joinRoom(id, isPrivate, skipPassCheck) {
  if (isPrivate && !skipPassCheck) {
    document.getElementById("joinPassField").classList.remove("hidden");
    document.getElementById("joinId").value = id;
    const pass = document.getElementById("joinPassword").value;
    if (!pass) { toast(t("password"), true); return; }
  }
  const name = document.getElementById("playerName").value || "Player";
  const res = await fetch(API + `/api/rooms/${id}/join`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      player_name: name,
      password: document.getElementById("joinPassword")?.value || null,
    }),
  });
  document.getElementById("joinPassField").classList.add("hidden");
  await handleJoinResult(await res.json());
}

function connectWs() {
  if (ws) ws.close();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/${roomId}/${playerId}`);
  ws.onmessage = e => {
    const msg = JSON.parse(e.data);
    if (msg.type === "state") {
      const wasTurn = state?.current_player === playerId;
      render(msg.data);
      if (!wasTurn && msg.data.current_player === playerId) playSound("turn");
    }
    if (msg.type === "error") toast(msg.message, true);
    if (msg.type === "chat") appendChat(msg.data);
  };
  ws.onclose = () => { if (roomId) setTimeout(connectWs, 2000); };
}

function send(action, amount, text) {
  const payload = { action, amount, text };
  if (action === "accept" || action === "reject") payload.request_id = text;
  if (ws?.readyState === 1) ws.send(JSON.stringify(payload));
}

function act(action) {
  const amount = action === "raise" ? +document.getElementById("raiseAmt").value
    : action === "draw" ? +document.getElementById("drawAmt").value : 0;
  send(action, amount);
}

function quickBet(mult) {
  if (!state) return;
  const toCall = state.current_bet - (state.players.find(p => p.id === playerId)?.bet || 0);
  const potBet = Math.max(Math.floor(state.pot * mult), state.min_raise || state.small_blind * 2);
  document.getElementById("raiseAmt").value = toCall + potBet;
  act("raise");
}

function sendChat() {
  const input = document.getElementById("chatInput");
  const text = input.value.trim();
  if (!text) return;
  send("chat", 0, text);
  input.value = "";
}

function appendChat(msg) {
  const log = document.getElementById("chatLog");
  const d = document.createElement("div");
  d.className = "chat-msg";
  d.innerHTML = `<span class="author">${esc(msg.name)}</span><span class="time">${msg.time}</span><br>${esc(msg.text)}`;
  log.appendChild(d);
  log.scrollTop = log.scrollHeight;
}

function copyRoomId() {
  if (!state) return;
  navigator.clipboard.writeText(state.id);
  toast(t("copied"));
}

function leave() {
  send("leave");
  ws?.close();
  ws = null; roomId = null; state = null;
  document.getElementById("game").classList.add("hidden");
  document.getElementById("lobby").classList.remove("hidden");
  document.getElementById("chatLog").innerHTML = "";
  document.getElementById("historyLog").innerHTML = "";
  loadRooms();
}

function stageLabel(stage) {
  return t("stages." + stage) || stage;
}

const STAGE_HINTS = {
  lobby: "hintStageLobby",
  preflop: "hintStagePreflop",
  flop: "hintStageFlop",
  turn: "hintStageTurn",
  river: "hintStageRiver",
  showdown: "hintStageShowdown",
  draw: "hintStageDraw",
};

function updateGameHint(s) {
  const el = document.getElementById("gameHint");
  const text = document.getElementById("gameHintText");
  const side = document.getElementById("sidebarHint");
  if (!el || !text) return;

  let hint = t(STAGE_HINTS[s.stage] || "hintWaiting");
  const isMyTurn = s.current_player === playerId;

  if (s.stage === "lobby") {
    if (s.pending_joins?.length && s.is_host) hint = t("hintHostAccept");
    else if (s.players.length >= 2) hint = t("hintPressStart");
    else hint = t("hintWaitPlayers");
  } else if (s.stage === "showdown") {
    hint = t("hintShowdown");
  } else if (isMyTurn) {
    hint = t("hintYourTurn") + " " + t(STAGE_HINTS[s.stage] || "");
  } else {
    hint = t("hintWaiting");
  }

  text.textContent = hint;
  if (side) side.textContent = hint;
  el.classList.toggle("hidden", s.stage === "lobby");
}

function render(s) {
  const prevStage = state?.stage;
  state = s;
  document.getElementById("lobby").classList.add("hidden");
  document.getElementById("game").classList.remove("hidden");

  document.getElementById("roomTitle").textContent = s.name;
  document.getElementById("variantLabel").textContent = s.variant_name;
  document.getElementById("stageLabel").textContent = stageLabel(s.stage);
  document.getElementById("blindsLabel").textContent = `${t("blinds")} ${s.small_blind}/${s.big_blind}`;
  document.getElementById("handNum").textContent = s.hand_num ? `${t("handNum")}${s.hand_num}` : "";
  document.getElementById("pot").textContent = s.pot;

  const msg = s.message || (s.stage === "lobby" ? t("waiting") : "");
  document.getElementById("message").textContent = msg;

  const winEl = document.getElementById("winners");
  if (s.winners?.length && s.stage === "showdown") {
    winEl.textContent = s.winners.map(w => `${w.name}: ${w.hand} (+${w.amount})`).join(" · ");
    if (prevStage !== "showdown") playSound("win");
  } else winEl.textContent = "";

  const comm = document.getElementById("community");
  comm.innerHTML = "";
  const maxComm = { holdem: 5, omaha: 5, short: 5, draw: 0 }[s.variant] || 5;
  for (let i = 0; i < maxComm; i++) {
    comm.appendChild(s.community[i] ? cardEl(s.community[i]) : cardEl(null, true));
  }

  const my = document.getElementById("myCards");
  my.innerHTML = "";
  (s.your_hole || []).forEach(c => my.appendChild(cardEl(c)));

  const pl = document.getElementById("players");
  pl.innerHTML = "";
  s.players.forEach(p => {
    const d = document.createElement("div");
    const isMe = p.id === playerId;
    d.className = "seat" + (p.id === s.current_player ? " active" : "") + (p.folded ? " folded" : "") + (isMe ? " me" : "");
    const dealer = p.id === s.dealer ? `<span class="dealer-chip">${t("dealer")}</span>` : "";
    d.innerHTML = `<div class="name">${dealer}${esc(p.name)}${isMe ? " (" + t("you") + ")" : ""}</div>
      <div class="stats">${p.chips} ${t("chips")} · ${t("bet")}: ${p.bet}${p.all_in ? " · ALL-IN" : ""}</div>`;
    const cs = document.createElement("div");
    cs.className = "cards";
    const showCards = s.stage === "showdown" || isMe;
    const count = showCards && p.hole?.length ? p.hole.length : (p.folded ? 0 : 2);
    const holeCount = p.hole?.length || (s.variant === "omaha" ? 4 : s.variant === "draw" ? 5 : 2);
    for (let i = 0; i < holeCount; i++) {
      cs.appendChild(showCards && p.hole[i] ? cardEl(p.hole[i]) : cardEl(null, !p.folded));
    }
    if (!p.folded && holeCount) d.appendChild(cs);
    pl.appendChild(d);
  });

  const hist = document.getElementById("historyLog");
  if (s.history?.length) {
    hist.innerHTML = s.history.slice().reverse().map(h =>
      `<div class="history-item"><strong>#${h.num}</strong> ${esc(h.winner)} — ${esc(h.hand)} (+${h.amount})</div>`
    ).join("");
  }

  const isMyTurn = s.current_player === playerId;
  const betting = !["lobby", "showdown"].includes(s.stage) && !(s.stage === "draw" && !s.draw_phase);
  const canPlay = isMyTurn && (betting || (s.stage === "draw" && s.draw_phase));
  document.getElementById("actions").classList.toggle("hidden", s.stage === "lobby" || s.stage === "showdown");
  document.getElementById("actions").classList.toggle("disabled-bar", !canPlay && betting);
  const turnBanner = document.getElementById("turnBanner");
  const lobbyHint = document.getElementById("lobbyHint");
  if (s.stage === "lobby") {
    turnBanner.classList.add("hidden");
    lobbyHint.classList.remove("hidden");
    lobbyHint.textContent = s.players.length >= 2 ? t("pressStart") : t("waiting");
  } else {
    lobbyHint.classList.add("hidden");
    turnBanner.classList.remove("hidden");
    if (isMyTurn) turnBanner.textContent = t("yourTurn");
    else {
      const cur = s.players.find(p => p.id === s.current_player);
      turnBanner.textContent = t("waitingTurn").replace("{name}", cur?.name || "…");
    }
  }
  document.getElementById("startBtn").style.display = s.stage === "lobby" ? "" : "none";
  document.getElementById("nextBtn").style.display = s.stage === "showdown" ? "" : "none";
  document.getElementById("drawGroup").classList.toggle("hidden", !(s.stage === "draw" && s.draw_phase));

  const pendingPanel = document.getElementById("pendingPanel");
  const pendingList = document.getElementById("pendingList");
  if (s.is_host && s.pending_joins?.length) {
    pendingPanel.classList.remove("hidden");
    pendingList.innerHTML = s.pending_joins.map(p => `
      <div class="pending-item">
        <span><strong>${esc(p.name)}</strong> ${t("wantsToJoin")}</span>
        <div>
          <button class="btn primary sm" onclick="send('accept',0,'${p.id}')">${t("accept")}</button>
          <button class="btn ghost sm" onclick="send('reject',0,'${p.id}')">${t("reject")}</button>
        </div>
      </div>`).join("");
  } else pendingPanel.classList.add("hidden");

  const myPlayer = s.players.find(p => p.id === playerId);
  const toCall = s.current_bet - (myPlayer?.bet || 0);
  const callBtn = document.getElementById("callBtn");
  const checkBtn = document.getElementById("checkBtn");
  if (toCall > 0) {
    callBtn.textContent = `${t("call")} ${toCall}`;
    callBtn.onclick = () => act("call");
    checkBtn.classList.add("hidden");
    callBtn.classList.remove("hidden");
  } else {
    checkBtn.classList.remove("hidden");
    callBtn.classList.add("hidden");
  }
  document.querySelectorAll("#actions .btn").forEach(b => {
    if (!canPlay) b.disabled = true;
    else b.disabled = false;
  });
  updateGameHint(s);
  document.querySelectorAll("[data-i18n-title]").forEach(el => {
    el.title = t(el.dataset.i18nTitle);
  });
}

function scheduleAd(delay) {
  clearTimeout(adTimer);
  adTimer = setTimeout(showAd, delay ?? 30000 + Math.random() * 60000);
}

function showAd() {
  const modal = document.getElementById("adModal");
  const link = document.getElementById("adLink");
  if (!modal || !link) return;
  link.href = AD_URL;
  modal.classList.remove("hidden");
}

function closeAd() {
  document.getElementById("adModal")?.classList.add("hidden");
  scheduleAd(120000 + Math.random() * 60000);
}

document.getElementById("adClose")?.addEventListener("click", closeAd);

document.getElementById("langSelect").value = lang;
applyI18n();
loadVariants();
loadRooms();
loadOpenRooms();
scheduleAd();
setInterval(() => { if (!roomId) { loadRooms(); loadOpenRooms(); } }, 5000);
