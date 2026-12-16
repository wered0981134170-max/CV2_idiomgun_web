import { HandLandmarker, FilesetResolver }
  from "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/vision_bundle.mjs";

let handLandmarker = null;
let lastVideoTime  = -1;

async function initMP() {
  const vision = await FilesetResolver.forVisionTasks(
    "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm"
  );
  handLandmarker = await HandLandmarker.createFromOptions(vision, {
    baseOptions: {
      modelAssetPath:
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
      delegate: "GPU",
    },
    runningMode: "VIDEO",
    numHands: 1,
  });
  const st = document.getElementById("cam-status");
  if (st) { st.textContent = "✅ 偵測器就緒"; st.style.color = "var(--neon-g)"; }
  window._mpReady = true;
}

async function startCamera() {
  const video = document.getElementById("camera-video");
  const st    = document.getElementById("cam-status");
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: 1280, height: 720, facingMode: "user" },
      audio: false,
    });
    video.srcObject = stream;
    await new Promise(res => { video.onloadedmetadata = res; });
    video.play();
    if (st) { st.textContent = "📷 攝影機就緒"; st.style.color = "var(--neon-g)"; }
  } catch (err) {
    if (st) { st.textContent = "⚠ " + err.message; st.style.color = "var(--neon-r)"; }
  }
}

const SMOOTH = 0.65, LOST_TIMEOUT = 800;
let smoothX = 0, smoothY = 0, lastValidX = 0, lastValidY = 0, lastSeenTime = 0;

// ── 手勢判定：食指伸直、中指彎曲，上下左右指都可以 ──────────
// 伸直的手指：指尖比第二關節離手腕更遠；彎曲則相反。只比距離，所以跟手的方向無關。
// w 是 worldLandmarks（3D、單位公尺），不受畫面長寬比影響。
// 已啟動時門檻放寬一點，避免在邊界一直閃爍。
function isPointing(w, wasActive) {
  const d = i => Math.hypot(w[i].x - w[0].x, w[i].y - w[0].y, w[i].z - w[0].z);
  const indexRatio  = d(8)  / d(6);
  const middleRatio = d(12) / d(10);
  return wasActive ? indexRatio > 1.05 && middleRatio < 1.10
                   : indexRatio > 1.12 && middleRatio < 1.02;
}
let pointing = false;

function detectHands(video) {
  if (!handLandmarker || !video || !video.videoWidth) return;
  if (video.currentTime === lastVideoTime) return;
  lastVideoTime = video.currentTime;
  const now = performance.now();
  const res = handLandmarker.detectForVideo(video, now);
  if (res.landmarks && res.landmarks.length > 0) {
    const lm = res.landmarks[0];
    lastSeenTime = now;

    pointing = isPointing(res.worldLandmarks[0], pointing);

    if (pointing) {
      const rx = 1 - lm[8].x;
      const tx = Math.max(0.02, Math.min(0.98, rx))      * window.innerWidth;
      const ty = Math.max(0.04, Math.min(0.90, lm[8].y)) * window.innerHeight;
      smoothX = SMOOTH * smoothX + (1 - SMOOTH) * tx;
      smoothY = SMOOTH * smoothY + (1 - SMOOTH) * ty;
      lastValidX = smoothX; lastValidY = smoothY;
      window._gesture = { thumbActive: true, x: smoothX, y: smoothY };
    } else {
      window._gesture = { thumbActive: false, x: smoothX, y: smoothY };
    }
  } else {
    if (now - lastSeenTime < LOST_TIMEOUT) {
      smoothX = lastValidX; smoothY = lastValidY;
      window._gesture = { thumbActive: true, x: smoothX, y: smoothY };
    } else {
      window._gesture = { thumbActive: false, x: smoothX, y: smoothY };
    }
  }
}

window._detectHands = detectHands;
window._gesture = { thumbActive: false, x: 0, y: 0 };
await initMP();
await startCamera();
