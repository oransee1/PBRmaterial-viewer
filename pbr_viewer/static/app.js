import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

// ---------- State ----------
const state = {
  materials: [],
  filtered: [],
  selected: null,
  meshType: "shaderball",
  aoFactor: 0.30,
  normalStrength: 1.0,
  tiling: 1,
  flipNormalY: false,
  useBumpAux: false,
  useCavity: false,
  useSpecular: false,
  showGrid: true,
  lightPreset: "studio",
};

// ---------- DOM ----------
const el = {
  folderInput: document.getElementById("folderInput"),
  pickFolderBtn: document.getElementById("pickFolderBtn"),
  scanBtn: document.getElementById("scanBtn"),
  sampleBtn: document.getElementById("sampleBtn"),
  searchInput: document.getElementById("searchInput"),
  filterSelect: document.getElementById("filterSelect"),
  galleryGrid: document.getElementById("galleryGrid"),
  galleryCount: document.getElementById("galleryCount"),
  viewportContainer: document.getElementById("viewportContainer"),
  vpMatTitle: document.getElementById("vpMatTitle"),
  vpMatMeta: document.getElementById("vpMatMeta"),
  vpLoading: document.getElementById("vpLoading"),
  meshSelector: document.getElementById("meshSelector"),
  lightPreset: document.getElementById("lightPreset"),
  toggleGridBtn: document.getElementById("toggleGridBtn"),
  resetCamBtn: document.getElementById("resetCamBtn"),
  prefixBadge: document.getElementById("prefixBadge"),
  aoSlider: document.getElementById("aoSlider"),
  aoVal: document.getElementById("aoVal"),
  nrmSlider: document.getElementById("nrmSlider"),
  nrmVal: document.getElementById("nrmVal"),
  tileSlider: document.getElementById("tileSlider"),
  tileVal: document.getElementById("tileVal"),
  flipNormalY: document.getElementById("flipNormalY"),
  useBumpAux: document.getElementById("useBumpAux"),
  useCavity: document.getElementById("useCavity"),
  useSpecular: document.getElementById("useSpecular"),
  mapsList: document.getElementById("mapsList"),
  logsList: document.getElementById("logsList"),
  importBlenderBtn: document.getElementById("importBlenderBtn"),
  viewScriptBtn: document.getElementById("viewScriptBtn"),
  actionStatus: document.getElementById("actionStatus"),
  scriptModal: document.getElementById("scriptModal"),
  scriptCode: document.getElementById("scriptCode"),
  closeModalBtn: document.getElementById("closeModalBtn"),
  copyScriptBtn: document.getElementById("copyScriptBtn"),
};

// ---------- Three.js Main Viewport ----------
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: false });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
el.viewportContainer.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, 1, 0.05, 100);
camera.position.set(2.3, 1.45, 2.5);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.07;
controls.target.set(0, 0.1, 0);

const pmrem = new THREE.PMREMGenerator(renderer);
const studioEnv = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
scene.environment = studioEnv;
scene.environmentIntensity = 0.85;

const keyLight = new THREE.DirectionalLight(0xffffff, 2.2);
keyLight.position.set(3.5, 4.5, 3.0);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(1024, 1024);
scene.add(keyLight);

const fillLight = new THREE.DirectionalLight(0xaecbff, 0.7);
fillLight.position.set(-3.5, 2.0, -2.5);
scene.add(fillLight);

const gridHelper = new THREE.GridHelper(12, 24, 0x3f4756, 0x262b35);
gridHelper.position.y = -1.02;
scene.add(gridHelper);

// Active material applied to preview mesh
const previewMat = new THREE.MeshPhysicalMaterial({
  color: 0x8b92a0,
  roughness: 0.5,
  metalness: 0.0,
});

const cradleMat = new THREE.MeshStandardMaterial({
  color: 0xe5e7eb,
  roughness: 0.35,
  metalness: 0.05,
});

const previewGroup = new THREE.Group();
scene.add(previewGroup);

function buildPreviewMesh(type) {
  while (previewGroup.children.length > 0) {
    const child = previewGroup.children.pop();
    if (child.geometry) child.geometry.dispose();
  }

  if (type === "shaderball") {
    const sphere = new THREE.Mesh(new THREE.SphereGeometry(0.88, 96, 64), previewMat);
    sphere.position.y = 0.15;
    sphere.castShadow = true;
    sphere.receiveShadow = true;
    previewGroup.add(sphere);

    // White shader-ball cradle (matching Blender viewport aesthetic)
    const cradleGeo = new THREE.CylinderGeometry(0.95, 0.82, 0.38, 64, 1, false);
    const cradle = new THREE.Mesh(cradleGeo, cradleMat);
    cradle.position.y = -0.62;
    cradle.receiveShadow = true;
    previewGroup.add(cradle);

    const ringGeo = new THREE.TorusGeometry(0.93, 0.07, 20, 64);
    const ring = new THREE.Mesh(ringGeo, cradleMat);
    ring.rotation.x = Math.PI / 2;
    ring.position.y = -0.43;
    previewGroup.add(ring);
  } else if (type === "sphere") {
    const sphere = new THREE.Mesh(new THREE.SphereGeometry(1.0, 96, 64), previewMat);
    sphere.castShadow = true;
    sphere.receiveShadow = true;
    previewGroup.add(sphere);
  } else if (type === "plane") {
    const plane = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.1, 2.4, 32, 1, 32), previewMat);
    plane.position.y = -0.45;
    plane.castShadow = true;
    plane.receiveShadow = true;
    previewGroup.add(plane);
  } else if (type === "corner") {
    const floor = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.1, 2.4), previewMat);
    floor.position.set(0, -0.85, 0);
    floor.receiveShadow = true;
    previewGroup.add(floor);

    const wallBack = new THREE.Mesh(new THREE.BoxGeometry(2.4, 1.9, 0.14), previewMat);
    wallBack.position.set(0, 0.1, -1.13);
    wallBack.castShadow = true;
    wallBack.receiveShadow = true;
    previewGroup.add(wallBack);

    const wallSide = new THREE.Mesh(new THREE.BoxGeometry(0.14, 1.9, 2.4), previewMat);
    wallSide.position.set(-1.13, 0.1, 0);
    wallSide.castShadow = true;
    wallSide.receiveShadow = true;
    previewGroup.add(wallSide);
  }
}

buildPreviewMesh(state.meshType);

function applyLightPreset(preset) {
  if (preset === "outdoor") {
    keyLight.color.setHex(0xfff4dc);
    keyLight.intensity = 2.8;
    fillLight.color.setHex(0x9bc4ff);
    fillLight.intensity = 0.9;
    scene.environmentIntensity = 1.05;
  } else if (preset === "warm") {
    keyLight.color.setHex(0xffd2a1);
    keyLight.intensity = 2.0;
    fillLight.color.setHex(0xffebd6);
    fillLight.intensity = 0.65;
    scene.environmentIntensity = 0.7;
  } else {
    keyLight.color.setHex(0xffffff);
    keyLight.intensity = 2.2;
    fillLight.color.setHex(0xaecbff);
    fillLight.intensity = 0.7;
    scene.environmentIntensity = 0.85;
  }
}

function resizeViewport() {
  const rect = el.viewportContainer.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return;
  renderer.setSize(rect.width, rect.height);
  camera.aspect = rect.width / rect.height;
  camera.updateProjectionMatrix();
}

window.addEventListener("resize", resizeViewport);
resizeViewport();

function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
}
animate();

// ---------- Texture Loading & Principled BSDF Mapping ----------
const texLoader = new THREE.TextureLoader();

function textureUrl(filePath) {
  return `/api/texture?path=${encodeURIComponent(filePath)}`;
}

function loadTextureAsync(filePath, isSRGB) {
  return new Promise((resolve, reject) => {
    texLoader.load(
      textureUrl(filePath),
      (tex) => {
        tex.wrapS = THREE.RepeatWrapping;
        tex.wrapT = THREE.RepeatWrapping;
        tex.repeat.set(state.tiling, state.tiling);
        tex.colorSpace = isSRGB ? THREE.SRGBColorSpace : THREE.NoColorSpace;
        tex.needsUpdate = true;
        resolve(tex);
      },
      undefined,
      (err) => reject(err)
    );
  });
}

function invertGrayTexture(tex) {
  const img = tex.image;
  const canvas = document.createElement("canvas");
  canvas.width = img.width;
  canvas.height = img.height;
  const ctx = canvas.getContext("2d");
  ctx.drawImage(img, 0, 0);
  const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const d = imgData.data;
  for (let i = 0; i < d.length; i += 4) {
    d[i] = 255 - d[i];
    d[i + 1] = 255 - d[i + 1];
    d[i + 2] = 255 - d[i + 2];
  }
  ctx.putImageData(imgData, 0, 0);
  const out = new THREE.CanvasTexture(canvas);
  out.wrapS = THREE.RepeatWrapping;
  out.wrapT = THREE.RepeatWrapping;
  out.repeat.set(state.tiling, state.tiling);
  out.colorSpace = THREE.NoColorSpace;
  return out;
}

function disposeMaterialMaps(mat) {
  ["map", "aoMap", "roughnessMap", "normalMap", "bumpMap", "metalnessMap", "specularIntensityMap"].forEach((k) => {
    if (mat[k]) {
      mat[k].dispose();
      mat[k] = null;
    }
  });
}

async function applyMaterialToViewport(matSet) {
  if (!matSet) return;
  el.vpLoading.classList.remove("hidden");
  el.vpMatTitle.textContent = matSet.name;
  el.vpMatMeta.textContent = `${matSet.map_count}개 맵 감지 · 접두사 ${matSet.prefix}`;

  disposeMaterialMaps(previewMat);
  previewMat.color.setHex(0xffffff);
  previewMat.roughness = 0.55;
  previewMat.metalness = 0.0;

  const maps = matSet.maps || {};
  try {
    if (maps.basecolor) {
      previewMat.map = await loadTextureAsync(maps.basecolor.path, true);
    } else {
      previewMat.color.setHex(0x888f9c);
    }

    if (maps.ao) {
      previewMat.aoMap = await loadTextureAsync(maps.ao.path, false);
      previewMat.aoMapIntensity = state.aoFactor;
    }

    if (maps.roughness) {
      previewMat.roughnessMap = await loadTextureAsync(maps.roughness.path, false);
      previewMat.roughness = 1.0;
    } else if (maps.gloss) {
      const glossTex = await loadTextureAsync(maps.gloss.path, false);
      previewMat.roughnessMap = invertGrayTexture(glossTex);
      glossTex.dispose();
      previewMat.roughness = 1.0;
    }

    if (maps.metallic) {
      previewMat.metalnessMap = await loadTextureAsync(maps.metallic.path, false);
      previewMat.metalness = 1.0;
    }

    if (maps.normal) {
      previewMat.normalMap = await loadTextureAsync(maps.normal.path, false);
      const ySign = state.flipNormalY ? -1 : 1;
      previewMat.normalScale.set(state.normalStrength, state.normalStrength * ySign);
    }

    if (maps.bump && (!maps.normal || state.useBumpAux)) {
      previewMat.bumpMap = await loadTextureAsync(maps.bump.path, false);
      previewMat.bumpScale = maps.normal ? 0.02 : 0.05;
    }

    if (maps.specular && state.useSpecular) {
      previewMat.specularIntensityMap = await loadTextureAsync(maps.specular.path, false);
    }

    previewMat.needsUpdate = true;
  } catch (err) {
    console.error("Failed loading material textures", err);
  } finally {
    el.vpLoading.classList.add("hidden");
  }
}

function updateLiveShaderUniforms() {
  previewMat.aoMapIntensity = state.aoFactor;
  const ySign = state.flipNormalY ? -1 : 1;
  previewMat.normalScale.set(state.normalStrength, state.normalStrength * ySign);
  ["map", "aoMap", "roughnessMap", "normalMap", "bumpMap", "metalnessMap", "specularIntensityMap"].forEach((k) => {
    if (previewMat[k]) {
      previewMat[k].repeat.set(state.tiling, state.tiling);
    }
  });
}

// ---------- Offscreen Gallery Thumbnail Renderer ----------
const thumbRenderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
thumbRenderer.setSize(256, 256);
thumbRenderer.outputColorSpace = THREE.SRGBColorSpace;
thumbRenderer.toneMapping = THREE.ACESFilmicToneMapping;
thumbRenderer.toneMappingExposure = 1.05;

const thumbScene = new THREE.Scene();
thumbScene.environment = studioEnv;
thumbScene.environmentIntensity = 0.9;
const thumbCam = new THREE.PerspectiveCamera(34, 1, 0.1, 20);
thumbCam.position.set(0, 0.15, 3.3);
thumbCam.lookAt(0, 0, 0);

const thumbKey = new THREE.DirectionalLight(0xffffff, 2.1);
thumbKey.position.set(2.5, 3.0, 2.5);
thumbScene.add(thumbKey);

const thumbMat = new THREE.MeshPhysicalMaterial({ color: 0x999999, roughness: 0.55 });
const thumbSphere = new THREE.Mesh(new THREE.SphereGeometry(0.95, 48, 32), thumbMat);
thumbScene.add(thumbSphere);

const thumbQueue = [];
let thumbBusy = false;

async function processThumbQueue() {
  if (thumbBusy || thumbQueue.length === 0) return;
  thumbBusy = true;

  while (thumbQueue.length > 0) {
    const { matSet, imgEl } = thumbQueue.shift();
    try {
      disposeMaterialMaps(thumbMat);
      thumbMat.color.setHex(0xffffff);
      thumbMat.roughness = 0.55;
      const m = matSet.maps || {};
      if (m.basecolor) thumbMat.map = await loadTextureAsync(m.basecolor.path, true);
      else thumbMat.color.setHex(0x888f9c);

      if (m.ao) {
        thumbMat.aoMap = await loadTextureAsync(m.ao.path, false);
        thumbMat.aoMapIntensity = 0.30;
      }
      if (m.roughness) {
        thumbMat.roughnessMap = await loadTextureAsync(m.roughness.path, false);
        thumbMat.roughness = 1.0;
      } else if (m.gloss) {
        const g = await loadTextureAsync(m.gloss.path, false);
        thumbMat.roughnessMap = invertGrayTexture(g);
        g.dispose();
        thumbMat.roughness = 1.0;
      }
      if (m.normal) thumbMat.normalMap = await loadTextureAsync(m.normal.path, false);

      thumbMat.needsUpdate = true;
      thumbRenderer.render(thumbScene, thumbCam);
      const dataUrl = thumbRenderer.domElement.toDataURL("image/png");
      imgEl.src = dataUrl;

      // Save to cache/{folder_hash}.png
      fetch("/api/cache_thumbnail", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: matSet.id, data_url: dataUrl }),
      }).catch(() => {});
    } catch (e) {
      console.warn("Thumbnail render skipped:", matSet.name, e);
    }
  }
  thumbBusy = false;
}

// ---------- UI Rendering ----------
function renderGallery() {
  const q = el.searchInput.value.trim().toLowerCase();
  const f = el.filterSelect.value;

  state.filtered = state.materials.filter((m) => {
    if (q && !m.name.toLowerCase().includes(q)) return false;
    const complete = m.has_basecolor && m.has_roughness && m.has_normal;
    if (f === "complete" && !complete) return false;
    if (f === "partial" && complete && (!m.warnings || m.warnings.length === 0)) return false;
    return true;
  });

  el.galleryCount.textContent = String(state.filtered.length);
  el.galleryGrid.innerHTML = "";

  if (state.filtered.length === 0) {
    el.galleryGrid.innerHTML = `<div class="empty-state">표시할 PBR 재질이 없습니다.</div>`;
    return;
  }

  const shortMap = {
    basecolor: "BC",
    ao: "AO",
    roughness: "RGH",
    gloss: "GLS",
    normal: "NRM",
    bump: "BMP",
    cavity: "CAV",
    specular: "SPC",
    metallic: "MTL",
  };

  for (const matSet of state.filtered) {
    const card = document.createElement("div");
    card.className = "mat-card" + (state.selected?.id === matSet.id ? " active" : "");

    const thumbWrap = document.createElement("div");
    thumbWrap.className = "mat-thumb-wrap";
    const img = document.createElement("img");
    img.alt = matSet.name;
    if (matSet.cached_thumbnail) {
      img.src = matSet.cached_thumbnail;
    } else {
      thumbQueue.push({ matSet, imgEl: img });
    }
    thumbWrap.appendChild(img);

    const body = document.createElement("div");
    body.className = "mat-card-body";
    const title = document.createElement("div");
    title.className = "mat-title";
    title.title = matSet.folder_path;
    title.textContent = matSet.name;

    const badges = document.createElement("div");
    badges.className = "mat-badges";
    Object.keys(matSet.maps || {}).forEach((k) => {
      const chip = document.createElement("span");
      chip.className = "map-chip";
      chip.textContent = shortMap[k] || k.toUpperCase();
      badges.appendChild(chip);
    });
    if (matSet.warnings && matSet.warnings.length > 0) {
      const wChip = document.createElement("span");
      wChip.className = "map-chip warn";
      wChip.textContent = `!${matSet.warnings.length}`;
      badges.appendChild(wChip);
    }

    body.appendChild(title);
    body.appendChild(badges);
    card.appendChild(thumbWrap);
    card.appendChild(body);

    card.addEventListener("click", () => selectMaterial(matSet));
    el.galleryGrid.appendChild(card);
  }

  processThumbQueue();
}

function renderInspector(matSet) {
  el.prefixBadge.textContent = matSet.prefix;
  el.importBlenderBtn.disabled = false;
  el.viewScriptBtn.disabled = false;

  el.mapsList.innerHTML = "";
  const entries = Object.values(matSet.maps || {});
  if (entries.length === 0) {
    el.mapsList.innerHTML = `<div class="muted">감지된 맵이 없습니다.</div>`;
  } else {
    for (const m of entries) {
      const row = document.createElement("div");
      row.className = "map-row";
      row.innerHTML = `
        <div class="map-row-top">
          <span class="map-type">${m.map_type}</span>
          <span class="cs-badge">${m.colorspace}</span>
        </div>
        <div class="map-file">${m.filename}</div>
        <div class="map-socket">→ ${m.target_socket}</div>
      `;
      el.mapsList.appendChild(row);
    }
  }

  el.logsList.innerHTML = `<div class="log-item info">보호 대상: Translucent_Glass_Blue (수정 금지)</div>`;
  (matSet.logs || []).forEach((msg) => {
    const item = document.createElement("div");
    item.className = "log-item";
    item.textContent = msg;
    el.logsList.appendChild(item);
  });
  (matSet.warnings || []).forEach((msg) => {
    const item = document.createElement("div");
    item.className = "log-item warn";
    item.textContent = msg;
    el.logsList.appendChild(item);
  });
}

function selectMaterial(matSet) {
  state.selected = matSet;
  renderGallery();
  renderInspector(matSet);
  applyMaterialToViewport(matSet);
}

// ---------- API Calls ----------
async function scanFolder(path, useSamples = false) {
  el.actionStatus.textContent = "폴더 스캔 중...";
  const res = await fetch("/api/scan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, use_samples: useSamples }),
  });
  const data = await res.json();
  if (!data.ok) {
    el.actionStatus.textContent = data.error || "스캔 실패";
    return;
  }
  el.folderInput.value = data.root_path;
  state.materials = data.materials || [];
  el.actionStatus.textContent = `${data.count}개 재질 폴더 로드됨`;
  renderGallery();
  if (state.materials.length > 0) {
    selectMaterial(state.materials[0]);
  }
}

function currentBlenderPayload() {
  return {
    folder_path: state.selected.folder_path,
    ao_factor: state.aoFactor,
    use_cavity: state.useCavity,
    flip_normal_y: state.flipNormalY,
    use_bump_with_normal: state.useBumpAux,
    use_specular: state.useSpecular,
  };
}

// ---------- Event Listeners ----------
el.pickFolderBtn.addEventListener("click", async () => {
  const res = await fetch("/api/pick-folder", { method: "POST", body: "{}" });
  const data = await res.json();
  if (data.path) {
    el.folderInput.value = data.path;
    await scanFolder(data.path, false);
  }
});

el.scanBtn.addEventListener("click", () => scanFolder(el.folderInput.value, false));
el.sampleBtn.addEventListener("click", () => scanFolder("", true));
el.searchInput.addEventListener("input", renderGallery);
el.filterSelect.addEventListener("change", renderGallery);

el.meshSelector.addEventListener("click", (e) => {
  const btn = e.target.closest(".tool-btn");
  if (!btn) return;
  el.meshSelector.querySelectorAll(".tool-btn").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  state.meshType = btn.dataset.mesh;
  buildPreviewMesh(state.meshType);
});

el.lightPreset.addEventListener("change", () => {
  state.lightPreset = el.lightPreset.value;
  applyLightPreset(state.lightPreset);
});

el.toggleGridBtn.addEventListener("click", () => {
  state.showGrid = !state.showGrid;
  gridHelper.visible = state.showGrid;
  el.toggleGridBtn.classList.toggle("active", state.showGrid);
});

el.resetCamBtn.addEventListener("click", () => {
  camera.position.set(2.3, 1.45, 2.5);
  controls.target.set(0, 0.1, 0);
  controls.update();
});

el.aoSlider.addEventListener("input", () => {
  state.aoFactor = parseFloat(el.aoSlider.value);
  el.aoVal.textContent = state.aoFactor.toFixed(2);
  updateLiveShaderUniforms();
});

el.nrmSlider.addEventListener("input", () => {
  state.normalStrength = parseFloat(el.nrmSlider.value);
  el.nrmVal.textContent = state.normalStrength.toFixed(2);
  updateLiveShaderUniforms();
});

el.tileSlider.addEventListener("input", () => {
  state.tiling = parseInt(el.tileSlider.value, 10);
  el.tileVal.textContent = `${state.tiling}x`;
  updateLiveShaderUniforms();
});

el.flipNormalY.addEventListener("change", () => {
  state.flipNormalY = el.flipNormalY.checked;
  updateLiveShaderUniforms();
});

[el.useBumpAux, el.useCavity, el.useSpecular].forEach((chk) => {
  chk.addEventListener("change", () => {
    state.useBumpAux = el.useBumpAux.checked;
    state.useCavity = el.useCavity.checked;
    state.useSpecular = el.useSpecular.checked;
    if (state.selected) applyMaterialToViewport(state.selected);
  });
});

el.importBlenderBtn.addEventListener("click", async () => {
  if (!state.selected) return;
  el.actionStatus.textContent = "BlenderMCP(127.0.0.1:9877)로 전송 중...";
  const res = await fetch("/api/blender/import", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(currentBlenderPayload()),
  });
  const data = await res.json();
  el.actionStatus.textContent = data.ok ? "Blender 임포트 성공!" : (data.error || "전송 실패");
});

el.viewScriptBtn.addEventListener("click", async () => {
  if (!state.selected) return;
  const res = await fetch("/api/blender/script", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(currentBlenderPayload()),
  });
  const data = await res.json();
  if (data.ok) {
    el.scriptCode.textContent = data.script;
    el.scriptModal.classList.remove("hidden");
  }
});

el.closeModalBtn.addEventListener("click", () => el.scriptModal.classList.add("hidden"));
el.copyScriptBtn.addEventListener("click", async () => {
  await navigator.clipboard.writeText(el.scriptCode.textContent);
  el.copyScriptBtn.textContent = "복사 완료!";
  setTimeout(() => (el.copyScriptBtn.textContent = "클립보드 복사"), 1500);
});

// Auto-load sample materials on startup
scanFolder("", true);
