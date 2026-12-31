import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { FBXLoader } from "three/addons/loaders/FBXLoader.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";

// ---------- Independent Tab States ----------
const state = {
  activeTab: "material",
  showGrid: true,
  lightPreset: "studio",
  materialTab: {
    folderPath: "",
    searchQuery: "",
    filterValue: "all",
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
    cameraPos: [2.3, 1.45, 2.5],
    cameraTarget: [0, 0.1, 0],
  },
  modelTab: {
    folderPath: "",
    searchQuery: "",
    extFilter: "all",
    models: [],
    filtered: [],
    selected: null,
    showBBox: true,
    wireframe: false,
    wheelMoveMode: "object",
    objectOffset: [0, 0, 0],
    placeAtCursor: true,
    skipGlassNormalFix: true,
    deduplicateMaterials: true,
    collectionName: "Imported_Assets",
    sizeMetersText: "-",
    logs: [],
    cameraPos: [3.2, 2.0, 3.2],
    cameraTarget: [0, 0.5, 0],
  },
};

// ---------- DOM ----------
const el = {
  tabMaterialBtn: document.getElementById("tabMaterialBtn"),
  tabModelBtn: document.getElementById("tabModelBtn"),
  folderInput: document.getElementById("folderInput"),
  pickFolderBtn: document.getElementById("pickFolderBtn"),
  pickFileBtn: document.getElementById("pickFileBtn"),
  scanBtn: document.getElementById("scanBtn"),
  sampleBtn: document.getElementById("sampleBtn"),
  searchInput: document.getElementById("searchInput"),
  filterSelect: document.getElementById("filterSelect"),
  modelExtFilter: document.getElementById("modelExtFilter"),
  libraryTitle: document.getElementById("libraryTitle"),
  galleryGrid: document.getElementById("galleryGrid"),
  galleryCount: document.getElementById("galleryCount"),
  viewportContainer: document.getElementById("viewportContainer"),
  vpMatTitle: document.getElementById("vpMatTitle"),
  vpMatMeta: document.getElementById("vpMatMeta"),
  vpLoading: document.getElementById("vpLoading"),
  meshSelector: document.getElementById("meshSelector"),
  modelTools: document.getElementById("modelTools"),
  toggleBBoxBtn: document.getElementById("toggleBBoxBtn"),
  toggleWireBtn: document.getElementById("toggleWireBtn"),
  wheelModeBtn: document.getElementById("wheelModeBtn"),
  resetObjPosBtn: document.getElementById("resetObjPosBtn"),
  lightPreset: document.getElementById("lightPreset"),
  toggleGridBtn: document.getElementById("toggleGridBtn"),
  resetCamBtn: document.getElementById("resetCamBtn"),
  inspectorTitle: document.getElementById("inspectorTitle"),
  prefixBadge: document.getElementById("prefixBadge"),
  materialInspectorBody: document.getElementById("materialInspectorBody"),
  modelInspectorBody: document.getElementById("modelInspectorBody"),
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
  modelFormatVal: document.getElementById("modelFormatVal"),
  modelSizeVal: document.getElementById("modelSizeVal"),
  modelCollectionVal: document.getElementById("modelCollectionVal"),
  placeAtCursorChk: document.getElementById("placeAtCursorChk"),
  skipGlassNormalChk: document.getElementById("skipGlassNormalChk"),
  dedupMaterialsChk: document.getElementById("dedupMaterialsChk"),
  modelLogsList: document.getElementById("modelLogsList"),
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
const camera = new THREE.PerspectiveCamera(40, 1, 0.05, 500);
camera.position.set(...state.materialTab.cameraPos);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.07;
controls.target.set(...state.materialTab.cameraTarget);
controls.mouseButtons = {
  LEFT: THREE.MOUSE.ROTATE,
  MIDDLE: null,
  RIGHT: THREE.MOUSE.PAN,
};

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

const hemiLight = new THREE.HemisphereLight(0xdbeafe, 0x334155, 0.75);
scene.add(hemiLight);

const gridHelper = new THREE.GridHelper(12, 24, 0x3f4756, 0x262b35);
gridHelper.position.y = -1.02;
scene.add(gridHelper);

// Material tab preview group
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

// Model tab preview group + bounding box helper + wireframe overlay
const modelGroup = new THREE.Group();
modelGroup.visible = false;
scene.add(modelGroup);
const wireOverlayGroup = new THREE.Group();
wireOverlayGroup.visible = false;
modelGroup.add(wireOverlayGroup);
let bboxHelper = null;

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

    const cradle = new THREE.Mesh(new THREE.CylinderGeometry(0.95, 0.82, 0.38, 64, 1, false), cradleMat);
    cradle.position.y = -0.62;
    cradle.receiveShadow = true;
    previewGroup.add(cradle);

    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.93, 0.07, 20, 64), cradleMat);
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

buildPreviewMesh(state.materialTab.meshType);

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

// ---------- Material Texture Loading & Principled BSDF Mapping ----------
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
        tex.repeat.set(state.materialTab.tiling, state.materialTab.tiling);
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
  out.repeat.set(state.materialTab.tiling, state.materialTab.tiling);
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
  const mt = state.materialTab;
  el.vpLoading.textContent = "텍스처 로딩 중...";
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
      previewMat.aoMapIntensity = mt.aoFactor;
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
      const ySign = mt.flipNormalY ? -1 : 1;
      previewMat.normalScale.set(mt.normalStrength, mt.normalStrength * ySign);
    }

    if (maps.bump && (!maps.normal || mt.useBumpAux)) {
      previewMat.bumpMap = await loadTextureAsync(maps.bump.path, false);
      previewMat.bumpScale = maps.normal ? 0.02 : 0.05;
    }

    if (maps.specular && mt.useSpecular) {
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
  const mt = state.materialTab;
  previewMat.aoMapIntensity = mt.aoFactor;
  const ySign = mt.flipNormalY ? -1 : 1;
  previewMat.normalScale.set(mt.normalStrength, mt.normalStrength * ySign);
  ["map", "aoMap", "roughnessMap", "normalMap", "bumpMap", "metalnessMap", "specularIntensityMap"].forEach((k) => {
    if (previewMat[k]) {
      previewMat[k].repeat.set(mt.tiling, mt.tiling);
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

// ---------- 3D Model Loading (Model Tab) ----------
const gltfLoader = new GLTFLoader();
const fbxLoader = new FBXLoader();
const objLoader = new OBJLoader();
const mtlLoader = new MTLLoader();

let activeModelRoot = null;
const modelBasePosition = new THREE.Vector3(0, 0, 0);
let isDraggingObject = false;
let lastPointer = { x: 0, y: 0 };

function emitObjectOffset() {
  console.info("[OBJECT_OFFSET]" + JSON.stringify({ offset: state.modelTab.objectOffset }));
}

function syncWheelMode(mode) {
  state.modelTab.wheelMoveMode = mode === "pan" ? "pan" : "object";
  const isObj = state.modelTab.wheelMoveMode === "object";
  controls.mouseButtons.MIDDLE = isObj ? null : THREE.MOUSE.PAN;
  if (el.wheelModeBtn) {
    el.wheelModeBtn.classList.toggle("active", isObj);
    el.wheelModeBtn.textContent = isObj ? "휠: 오브젝트 이동" : "휠: 카메라 팬";
  }
}

function resetObjectOffset() {
  if (!activeModelRoot) return;
  activeModelRoot.position.copy(modelBasePosition);
  wireOverlayGroup.position.set(0, 0, 0);
  if (bboxHelper) {
    bboxHelper.box.setFromObject(activeModelRoot);
  }
  state.modelTab.objectOffset = [0, 0, 0];
  emitObjectOffset();
}

renderer.domElement.addEventListener("pointerdown", (e) => {
  if (
    e.button === 1 &&
    state.activeTab === "model" &&
    state.modelTab.wheelMoveMode === "object" &&
    activeModelRoot !== null
  ) {
    e.preventDefault();
    isDraggingObject = true;
    lastPointer = { x: e.clientX, y: e.clientY };
    renderer.domElement.setPointerCapture?.(e.pointerId);
  }
});

renderer.domElement.addEventListener("pointermove", (e) => {
  if (!isDraggingObject || !activeModelRoot) return;
  const dx = e.clientX - lastPointer.x;
  const dy = e.clientY - lastPointer.y;
  lastPointer = { x: e.clientX, y: e.clientY };

  const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0).normalize();
  const up = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 1).normalize();
  const dist = Math.max(camera.position.distanceTo(controls.target), 0.1);
  const worldHeight = 2 * dist * Math.tan(THREE.MathUtils.degToRad(camera.fov * 0.5));
  const factor = worldHeight / Math.max(renderer.domElement.clientHeight, 1);

  const delta = new THREE.Vector3()
    .addScaledVector(right, dx * factor)
    .addScaledVector(up, -dy * factor);

  activeModelRoot.position.add(delta);
  wireOverlayGroup.position.add(delta);
  if (bboxHelper) {
    bboxHelper.box.setFromObject(activeModelRoot);
  }
  const off = activeModelRoot.position.clone().sub(modelBasePosition);
  state.modelTab.objectOffset = [off.x, off.y, off.z];
});

function stopObjectDrag() {
  if (!isDraggingObject) return;
  isDraggingObject = false;
  emitObjectOffset();
}

renderer.domElement.addEventListener("pointerup", stopObjectDrag);
renderer.domElement.addEventListener("pointercancel", stopObjectDrag);
window.addEventListener("blur", stopObjectDrag);

function clearModelGroup() {
  activeModelRoot = null;
  isDraggingObject = false;
  modelBasePosition.set(0, 0, 0);
  wireOverlayGroup.position.set(0, 0, 0);
  state.modelTab.objectOffset = [0, 0, 0];
  emitObjectOffset();
  if (bboxHelper) {
    scene.remove(bboxHelper);
    bboxHelper.dispose?.();
    bboxHelper = null;
  }
  while (wireOverlayGroup.children.length > 0) {
    const line = wireOverlayGroup.children.pop();
    if (line.geometry) line.geometry.dispose();
  }
  for (let i = modelGroup.children.length - 1; i >= 0; i--) {
    const child = modelGroup.children[i];
    if (child === wireOverlayGroup) continue;
    modelGroup.remove(child);
    child.traverse((node) => {
      if (node.geometry) node.geometry.dispose();
      if (node.material) {
        const mats = Array.isArray(node.material) ? node.material : [node.material];
        mats.forEach((m) => m.dispose?.());
      }
    });
  }
}

function applyModelWireframe(enabled) {
  wireOverlayGroup.visible = Boolean(enabled);
}

function frameCameraToBox(box) {
  if (!box || box.isEmpty()) return;
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);

  const diag = Math.max(size.length(), 0.5);
  if (diag > 100) {
    camera.near = Math.max(0.5, diag * 0.002);
    camera.far = Math.max(5000, diag * 15);
  } else {
    camera.near = Math.max(0.01, diag * 0.001);
    camera.far = Math.max(1000, diag * 10);
  }
  camera.updateProjectionMatrix();

  controls.target.copy(center);
  controls.maxDistance = Math.max(500, diag * 8);
  camera.position.set(center.x + diag * 0.85, center.y + diag * 0.6, center.z + diag * 0.85);
  controls.update();

  const targetGridSpan = Math.max(10, Math.ceil(diag * 1.5));
  const gridScale = Math.max(1, targetGridSpan / 12);
  gridHelper.scale.set(gridScale, 1, gridScale);
}

function isBlackOrEmptyMaterial(mat) {
  if (!mat) return true;
  if (!mat.map && mat.color && mat.color.getHex() === 0x000000) return true;
  return false;
}

function normalizeLoadedModel(rootObj, reqId = activeModelRequestId) {
  if (reqId !== activeModelRequestId) return;
  const fileName = state.modelTab.selected?.filename || "";
  emitModelProgress(reqId, fileName, "solid_convert", 75, "메시 순회 및 솔리드 폴백 적용 중...");

  // Always start in solid mode on model load
  state.modelTab.wireframe = false;
  el.toggleWireBtn.classList.remove("active");

  const fallbackMat = new THREE.MeshStandardMaterial({
    color: 0x9aa3b2,
    roughness: 0.75,
    metalness: 0.05,
    side: THREE.DoubleSide,
    wireframe: false,
  });

  const wireLineMat = new THREE.LineBasicMaterial({
    color: 0x60a5fa,
    transparent: true,
    opacity: 0.55,
  });

  let meshCount = 0;
  let vertexCount = 0;
  const noTex = state.modelTab.selected && !state.modelTab.selected.has_textures && state.modelTab.selected.ext !== ".glb";

  rootObj.traverse((node) => {
    if (node.isMesh) {
      meshCount += 1;
      const posAttr = node.geometry?.attributes?.position;
      if (posAttr) vertexCount += posAttr.count;
      node.castShadow = true;
      node.receiveShadow = true;
      if (!node.material) {
        node.material = fallbackMat.clone();
      } else {
        const mats = Array.isArray(node.material) ? node.material : [node.material];
        node.material = mats.map((m) => {
          const mat = (noTex && isBlackOrEmptyMaterial(m)) || !m ? fallbackMat.clone() : m;
          mat.wireframe = false;
          return mat;
        });
        if (node.material.length === 1) node.material = node.material[0];
      }
    }
  });

  modelGroup.add(rootObj);

  const box = new THREE.Box3().setFromObject(rootObj);
  if (meshCount === 0 || box.isEmpty()) {
    state.modelTab.sizeMetersText = "측정 불가";
    el.modelSizeVal.textContent = "측정 불가";
    el.vpMatMeta.textContent = `파싱 결과: meshCount=${meshCount}, vertexCount=${vertexCount} — [오브젝트 추가] 또는 bpy 스크립트 복사 사용`;
    return;
  }

  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);

  // Place bottom on grid plane (-1.02) and center horizontally
  rootObj.position.x -= center.x;
  rootObj.position.z -= center.z;
  rootObj.position.y -= box.min.y + 1.02;
  activeModelRoot = rootObj;
  modelBasePosition.copy(rootObj.position);
  wireOverlayGroup.position.set(0, 0, 0);
  state.modelTab.objectOffset = [0, 0, 0];
  emitObjectOffset();

  const updatedBox = new THREE.Box3().setFromObject(rootObj);
  bboxHelper = new THREE.Box3Helper(updatedBox, 0x4f8cff);
  bboxHelper.visible = state.activeTab === "model" && state.modelTab.showBBox;
  scene.add(bboxHelper);

  // Build separate non-destructive wireframe overlay after positioning rootObj
  rootObj.updateMatrixWorld(true);
  rootObj.traverse((node) => {
    if (node.isMesh && node.geometry) {
      const edgesGeo = new THREE.EdgesGeometry(node.geometry, 20);
      const lineSeg = new THREE.LineSegments(edgesGeo, wireLineMat);
      lineSeg.applyMatrix4(node.matrixWorld);
      wireOverlayGroup.add(lineSeg);
    }
  });
  applyModelWireframe(false);
  emitModelProgress(reqId, fileName, "framing", 90, "바운딩 박스 및 카메라 프레이밍 중...");

  frameCameraToBox(updatedBox);

  const maxDim = Math.max(size.x, size.y, size.z);
  state.modelTab.sizeMetersText = `${size.x.toFixed(2)} × ${size.y.toFixed(2)} × ${size.z.toFixed(2)} m`;
  el.modelSizeVal.textContent = state.modelTab.sizeMetersText;

  const scaleHint = maxDim > 100 ? " · [INFO] 대형 스케일(>100m, cm 단위 가능성)" : "";
  if (maxDim > 100) {
    console.info(`[LARGE_SCALE_FBX] ${state.modelTab.sizeMetersText}`);
  }
  el.vpMatMeta.textContent = `${state.modelTab.selected?.ext?.toUpperCase() || ""} · ${state.modelTab.sizeMetersText} · meshes=${meshCount}, verts=${vertexCount}${scaleHint}`;
  emitModelProgress(reqId, fileName, "done", 100, `로드 완료 (meshes=${meshCount}, verts=${vertexCount})`);
}

let activeModelRequestId = 0;

function emitModelProgress(requestId, fileName, phase, percent, message, indeterminate = false) {
  if (requestId !== activeModelRequestId) return;
  const rounded = Math.max(0, Math.min(100, Math.round(percent)));
  if (phase !== "done" && phase !== "error") {
    el.vpLoading.textContent = indeterminate ? `${message}` : `${message} (${rounded}%)`;
  }
  console.info(
    "[PROGRESS_JSON]" +
      JSON.stringify({
        type: "model_load_progress",
        requestId: requestId,
        request_id: requestId,
        fileName,
        phase,
        percent: rounded,
        message,
        indeterminate,
      })
  );
}

function loadWithProgress(loader, url, reqId, fileName) {
  return new Promise((resolve, reject) => {
    loader.load(
      url,
      (result) => resolve(result),
      (evt) => {
        if (reqId !== activeModelRequestId) return;
        if (evt && evt.lengthComputable && evt.total > 0) {
          const pct = Math.min(70, (evt.loaded / evt.total) * 70);
          emitModelProgress(reqId, fileName, "parsing", pct, "모델 다운로드/파싱 중...", false);
        } else {
          emitModelProgress(reqId, fileName, "parsing", 35, "모델 다운로드/파싱 중...", true);
        }
      },
      (err) => reject(err)
    );
  });
}

async function loadModelToViewport(modelAsset) {
  if (!modelAsset) return;
  const reqId = modelAsset.request_id || ++activeModelRequestId;
  activeModelRequestId = reqId;
  clearModelGroup();
  el.vpMatTitle.textContent = modelAsset.filename;
  el.vpMatMeta.textContent = `${modelAsset.ext.toUpperCase()} 모델 로딩 중...`;
  state.modelTab.sizeMetersText = "-";
  el.modelSizeVal.textContent = "-";

  if (modelAsset.preview_mode === "blender_only" || !modelAsset.preview_url) {
    el.vpMatMeta.textContent = "USD 포맷 — 웹 뷰어 미리보기 미지원 (Blender 직접 반입 가능)";
    emitModelProgress(reqId, modelAsset.filename, "done", 100, "USD 안내 표시 완료");
    return;
  }

  const MAX_BROWSER_PREVIEW_BYTES = 150 * 1024 * 1024;
  if (modelAsset.size_bytes && modelAsset.size_bytes > MAX_BROWSER_PREVIEW_BYTES) {
    const mb = (modelAsset.size_bytes / (1024 * 1024)).toFixed(1);
    el.vpMatMeta.textContent = `초대용량 파일(${mb} MB) — 브라우저 메모리 보호를 위해 자동 미리보기 생략 ([오브젝트 추가]로 직접 반입 가능)`;
    emitModelProgress(reqId, modelAsset.filename, "done", 100, `대용량(${mb} MB) — 직접 반입 권장`);
    return;
  }

  el.vpLoading.textContent = modelAsset.ext === ".blend" ? ".blend → .glb 변환 및 로딩 중..." : "3D 모델 로딩 중...";
  el.vpLoading.classList.remove("hidden");
  emitModelProgress(reqId, modelAsset.filename, "parsing", 0, "모델 로딩 시작...");

  try {
    if (modelAsset.ext === ".blend") {
      const resp = await fetch(modelAsset.preview_url);
      if (reqId !== activeModelRequestId) return;
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        throw new Error(errData.error || `.blend 변환 실패 (${resp.status})`);
      }
      const buf = await resp.arrayBuffer();
      if (reqId !== activeModelRequestId) return;
      emitModelProgress(reqId, modelAsset.filename, "parsing", 65, ".glb 파싱 중...");
      const gltf = await gltfLoader.parseAsync(buf, "");
      normalizeLoadedModel(gltf.scene, reqId);
    } else if (modelAsset.format_group === "glb") {
      const gltf = await loadWithProgress(gltfLoader, modelAsset.preview_url, reqId, modelAsset.filename);
      normalizeLoadedModel(gltf.scene, reqId);
    } else if (modelAsset.format_group === "fbx") {
      const fbx = await loadWithProgress(fbxLoader, modelAsset.preview_url, reqId, modelAsset.filename);
      normalizeLoadedModel(fbx, reqId);
    } else if (modelAsset.format_group === "obj") {
      if (modelAsset.mtl_url) {
        const mtlBase = modelAsset.mtl_url.substring(0, modelAsset.mtl_url.lastIndexOf("/") + 1);
        mtlLoader.setResourcePath(mtlBase);
        const materials = await mtlLoader.loadAsync(modelAsset.mtl_url);
        materials.preload();
        objLoader.setMaterials(materials);
      } else {
        objLoader.setMaterials(null);
      }
      const obj = await loadWithProgress(objLoader, modelAsset.preview_url, reqId, modelAsset.filename);
      normalizeLoadedModel(obj, reqId);
    }
  } catch (err) {
    if (reqId !== activeModelRequestId) return;
    console.error("Model load error:", err);
    el.vpMatMeta.textContent = `파싱 실패 (meshCount=0): ${err.message} — [오브젝트 추가] 또는 bpy 스크립트 클립보드 복사 사용`;
    appendModelLog(`[WARN] 미리보기 실패: ${err.message}`, true);
    emitModelProgress(reqId, modelAsset.filename, "error", 0, err.message || "파싱 실패");
  } finally {
    if (reqId === activeModelRequestId) {
      el.vpLoading.classList.add("hidden");
    }
  }
}

// ---------- UI Rendering (Material Tab) ----------
function renderMaterialGallery() {
  const mt = state.materialTab;
  const q = el.searchInput.value.trim().toLowerCase();
  const f = el.filterSelect.value;

  mt.filtered = mt.materials.filter((m) => {
    if (q && !m.name.toLowerCase().includes(q)) return false;
    const complete = m.has_basecolor && m.has_roughness && m.has_normal;
    if (f === "complete" && !complete) return false;
    if (f === "partial" && complete && (!m.warnings || m.warnings.length === 0)) return false;
    return true;
  });

  el.galleryCount.textContent = String(mt.filtered.length);
  el.galleryGrid.innerHTML = "";

  if (mt.filtered.length === 0) {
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

  for (const matSet of mt.filtered) {
    const card = document.createElement("div");
    card.className = "mat-card" + (mt.selected?.id === matSet.id ? " active" : "");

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

function renderMaterialInspector(matSet) {
  if (!matSet) {
    el.prefixBadge.textContent = "-";
    el.importBlenderBtn.disabled = true;
    el.viewScriptBtn.disabled = true;
    return;
  }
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
  state.materialTab.selected = matSet;
  renderMaterialGallery();
  renderMaterialInspector(matSet);
  applyMaterialToViewport(matSet);
}

// ---------- UI Rendering (Model Tab) ----------
function appendModelLog(msg, isWarn = false) {
  state.modelTab.logs.unshift({ msg, isWarn });
  if (state.modelTab.logs.length > 20) state.modelTab.logs.pop();
  if (state.activeTab === "model") {
    renderModelLogs(state.modelTab.selected);
  }
}

function renderModelLogs(modelAsset) {
  el.modelLogsList.innerHTML = `
    <div class="log-item info">격리 컬렉션: Imported_Assets · METRIC 1.0m 유지</div>
    <div class="log-item info">잠금: Lighting_Rig · Architecture_Wall · ModelHouse_Floor</div>
  `;
  if (modelAsset && modelAsset.warnings) {
    modelAsset.warnings.forEach((w) => {
      const div = document.createElement("div");
      div.className = "log-item warn";
      div.textContent = w;
      el.modelLogsList.appendChild(div);
    });
  }
  state.modelTab.logs.forEach((entry) => {
    const div = document.createElement("div");
    div.className = entry.isWarn ? "log-item warn" : "log-item";
    div.textContent = entry.msg;
    el.modelLogsList.appendChild(div);
  });
}

function renderModelGallery() {
  const mt = state.modelTab;
  const q = el.searchInput.value.trim().toLowerCase();
  const extF = el.modelExtFilter.value;

  mt.filtered = mt.models.filter((m) => {
    if (q && !m.filename.toLowerCase().includes(q)) return false;
    if (extF !== "all") {
      if (extF === ".glb" && m.ext !== ".glb" && m.ext !== ".gltf") return false;
      else if (extF === ".usd" && !m.ext.startsWith(".usd")) return false;
      else if (extF !== ".glb" && extF !== ".usd" && m.ext !== extF) return false;
    }
    return true;
  });

  el.galleryCount.textContent = String(mt.filtered.length);
  el.galleryGrid.innerHTML = "";

  if (mt.filtered.length === 0) {
    el.galleryGrid.innerHTML = `<div class="empty-state">3D 모델 폴더 또는 파일을 선택하고 [스캔]을 누르세요.</div>`;
    return;
  }

  for (const modelAsset of mt.filtered) {
    const card = document.createElement("div");
    card.className = "mat-card" + (mt.selected?.id === modelAsset.id ? " active" : "");

    const thumbWrap = document.createElement("div");
    thumbWrap.className = "mat-thumb-wrap";
    thumbWrap.innerHTML = `
      <div class="model-thumb-preview">
        <span class="model-ext-badge">${modelAsset.ext.replace(".", "").toUpperCase()}</span>
        <span class="model-sub-ext">${(modelAsset.size_bytes / 1024).toFixed(1)} KB</span>
      </div>
    `;

    const body = document.createElement("div");
    body.className = "mat-card-body";
    const title = document.createElement("div");
    title.className = "mat-title";
    title.title = modelAsset.file_path;
    title.textContent = modelAsset.filename;

    const badges = document.createElement("div");
    badges.className = "mat-badges";

    const fmtChip = document.createElement("span");
    fmtChip.className = "map-chip";
    fmtChip.textContent = modelAsset.format_group.toUpperCase();
    badges.appendChild(fmtChip);

    if (modelAsset.has_mtl) {
      const mtlChip = document.createElement("span");
      mtlChip.className = "map-chip ok";
      mtlChip.textContent = "MTL";
      badges.appendChild(mtlChip);
    }
    if (modelAsset.has_textures) {
      const texChip = document.createElement("span");
      texChip.className = "map-chip ok";
      texChip.textContent = `TEX ${modelAsset.texture_count}`;
      badges.appendChild(texChip);
    } else if (modelAsset.ext !== ".glb") {
      const noTexChip = document.createElement("span");
      noTexChip.className = "map-chip warn";
      noTexChip.textContent = "NO TEX";
      badges.appendChild(noTexChip);
    }

    body.appendChild(title);
    body.appendChild(badges);
    card.appendChild(thumbWrap);
    card.appendChild(body);

    card.addEventListener("click", () => selectModel(modelAsset));
    el.galleryGrid.appendChild(card);
  }
}

function renderModelInspector(modelAsset) {
  if (!modelAsset) {
    el.prefixBadge.textContent = "-";
    el.modelFormatVal.textContent = "-";
    el.modelSizeVal.textContent = "-";
    el.importBlenderBtn.disabled = true;
    el.viewScriptBtn.disabled = true;
    renderModelLogs(null);
    return;
  }

  el.prefixBadge.textContent = modelAsset.ext.replace(".", "").toUpperCase();
  el.modelFormatVal.textContent = `${modelAsset.ext} (${modelAsset.format_group})`;
  el.modelSizeVal.textContent = state.modelTab.sizeMetersText;
  el.modelCollectionVal.textContent = state.modelTab.collectionName;
  el.importBlenderBtn.disabled = false;
  el.viewScriptBtn.disabled = false;
  renderModelLogs(modelAsset);
}

function selectModel(modelAsset) {
  state.modelTab.selected = modelAsset;
  renderModelGallery();
  renderModelInspector(modelAsset);
  loadModelToViewport(modelAsset);
}

// ---------- Tab Switching (Independent State Preservation) ----------
function switchTab(nextTab) {
  if (state.activeTab === nextTab) return;

  // Save outgoing tab state
  const prevState = state.activeTab === "material" ? state.materialTab : state.modelTab;
  prevState.folderPath = el.folderInput.value;
  prevState.searchQuery = el.searchInput.value;
  prevState.cameraPos = [camera.position.x, camera.position.y, camera.position.z];
  prevState.cameraTarget = [controls.target.x, controls.target.y, controls.target.z];

  state.activeTab = nextTab;
  const isModel = nextTab === "model";

  el.tabMaterialBtn.classList.toggle("active", !isModel);
  el.tabMaterialBtn.setAttribute("aria-selected", String(!isModel));
  el.tabModelBtn.classList.toggle("active", isModel);
  el.tabModelBtn.setAttribute("aria-selected", String(isModel));

  // Header controls
  el.pickFileBtn.classList.toggle("hidden", !isModel);
  el.sampleBtn.classList.toggle("hidden", isModel);
  el.filterSelect.classList.toggle("hidden", isModel);
  el.modelExtFilter.classList.toggle("hidden", !isModel);

  // Viewport toolbars & 3D groups
  el.meshSelector.classList.toggle("hidden", isModel);
  el.modelTools.classList.toggle("hidden", !isModel);
  previewGroup.visible = !isModel;
  modelGroup.visible = isModel;
  if (bboxHelper) bboxHelper.visible = isModel && state.modelTab.showBBox;

  // Inspector panels
  el.materialInspectorBody.classList.toggle("hidden", isModel);
  el.modelInspectorBody.classList.toggle("hidden", !isModel);

  // Restore incoming tab state
  const nextState = isModel ? state.modelTab : state.materialTab;
  el.folderInput.value = nextState.folderPath;
  el.folderInput.placeholder = isModel
    ? "3D 모델 폴더 또는 파일 경로 입력 (.glb, .fbx, .obj, .usd, .blend)..."
    : "재질 폴더 경로 입력 또는 [폴더 선택] 클릭...";
  el.searchInput.value = nextState.searchQuery;
  el.searchInput.placeholder = isModel ? "모델 검색..." : "재질 검색...";

  camera.position.set(...nextState.cameraPos);
  controls.target.set(...nextState.cameraTarget);
  controls.update();

  if (isModel) {
    el.libraryTitle.textContent = "모델 라이브러리";
    el.inspectorTitle.textContent = "모델 인스펙터";
    el.importBlenderBtn.textContent = "오브젝트 추가";
    renderModelGallery();
    renderModelInspector(state.modelTab.selected);
    if (state.modelTab.selected) {
      el.vpMatTitle.textContent = state.modelTab.selected.filename;
      el.vpMatMeta.textContent = `${state.modelTab.selected.ext.toUpperCase()} · ${state.modelTab.sizeMetersText}`;
    } else {
      el.vpMatTitle.textContent = "선택된 모델 없음";
      el.vpMatMeta.textContent = "드래그: 회전 · 휠: 줌 · 우클릭: 이동";
    }
  } else {
    el.libraryTitle.textContent = "재질 라이브러리";
    el.inspectorTitle.textContent = "PBR 인스펙터";
    el.importBlenderBtn.textContent = "임포트 [PBR] 재질 블렌더 추가";
    renderMaterialGallery();
    renderMaterialInspector(state.materialTab.selected);
    if (state.materialTab.selected) {
      el.vpMatTitle.textContent = state.materialTab.selected.name;
      el.vpMatMeta.textContent = `${state.materialTab.selected.map_count}개 맵 감지 · 접두사 ${state.materialTab.selected.prefix}`;
    } else {
      el.vpMatTitle.textContent = "선택된 재질 없음";
      el.vpMatMeta.textContent = "드래그: 회전 · 휠: 줌 · 우클릭: 이동";
    }
  }
}

// ---------- API Calls ----------
async function scanMaterialFolder(path, useSamples = false) {
  el.actionStatus.textContent = "재질 폴더 스캔 중...";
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
  state.materialTab.folderPath = data.root_path;
  if (state.activeTab === "material") el.folderInput.value = data.root_path;
  state.materialTab.materials = data.materials || [];
  el.actionStatus.textContent = `${data.count}개 재질 폴더 로드됨`;
  renderMaterialGallery();
  if (state.materialTab.materials.length > 0) {
    selectMaterial(state.materialTab.materials[0]);
  } else {
    renderMaterialInspector(null);
  }
}

async function scanModels(path) {
  if (!path || !path.trim()) {
    el.actionStatus.textContent = "스캔할 모델 폴더 또는 파일 경로를 입력하세요.";
    return;
  }
  el.actionStatus.textContent = "3D 모델 스캔 중...";
  const res = await fetch("/api/models/scan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path: path.trim(), ext_filter: state.modelTab.extFilter }),
  });
  const data = await res.json();
  if (!data.ok) {
    el.actionStatus.textContent = data.error || "모델 스캔 실패";
    return;
  }
  state.modelTab.folderPath = data.root_path;
  if (state.activeTab === "model") el.folderInput.value = data.root_path;
  state.modelTab.models = data.models || [];
  el.actionStatus.textContent = `${data.count}개 3D 모델 로드됨`;
  renderModelGallery();
  if (state.modelTab.models.length > 0) {
    selectModel(state.modelTab.models[0]);
  } else {
    state.modelTab.selected = null;
    clearModelGroup();
    renderModelInspector(null);
  }
}

function currentMaterialPayload() {
  const mt = state.materialTab;
  return {
    folder_path: mt.selected.folder_path,
    ao_factor: mt.aoFactor,
    use_cavity: mt.useCavity,
    flip_normal_y: mt.flipNormalY,
    use_bump_with_normal: mt.useBumpAux,
    use_specular: mt.useSpecular,
  };
}

function currentObjectPayload() {
  const mt = state.modelTab;
  return {
    file_path: mt.selected.file_path,
    ext: mt.selected.ext,
    collection_name: mt.collectionName,
    place_at_cursor: mt.placeAtCursor,
    scale_mode: "m_normalized_1to1",
    deduplicate_materials: mt.deduplicateMaterials,
    skip_glass_normal_fix: mt.skipGlassNormalFix,
  };
}

// ---------- Event Listeners ----------
el.tabMaterialBtn.addEventListener("click", () => switchTab("material"));
el.tabModelBtn.addEventListener("click", () => switchTab("model"));

el.pickFolderBtn.addEventListener("click", async () => {
  const res = await fetch("/api/pick-folder", { method: "POST", body: "{}" });
  const data = await res.json();
  if (data.path) {
    el.folderInput.value = data.path;
    if (state.activeTab === "material") await scanMaterialFolder(data.path, false);
    else await scanModels(data.path);
  }
});

el.pickFileBtn.addEventListener("click", async () => {
  const res = await fetch("/api/pick-model-file", { method: "POST", body: "{}" });
  const data = await res.json();
  if (data.path) {
    el.folderInput.value = data.path;
    await scanModels(data.path);
  }
});

el.scanBtn.addEventListener("click", () => {
  if (state.activeTab === "material") scanMaterialFolder(el.folderInput.value, false);
  else scanModels(el.folderInput.value);
});

el.sampleBtn.addEventListener("click", () => scanMaterialFolder("", true));

el.searchInput.addEventListener("input", () => {
  if (state.activeTab === "material") renderMaterialGallery();
  else renderModelGallery();
});

el.filterSelect.addEventListener("change", () => {
  state.materialTab.filterValue = el.filterSelect.value;
  renderMaterialGallery();
});

el.modelExtFilter.addEventListener("change", () => {
  state.modelTab.extFilter = el.modelExtFilter.value;
  renderModelGallery();
});

el.meshSelector.addEventListener("click", (e) => {
  const btn = e.target.closest(".tool-btn");
  if (!btn) return;
  el.meshSelector.querySelectorAll(".tool-btn").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  state.materialTab.meshType = btn.dataset.mesh;
  buildPreviewMesh(state.materialTab.meshType);
});

el.toggleBBoxBtn.addEventListener("click", () => {
  state.modelTab.showBBox = !state.modelTab.showBBox;
  el.toggleBBoxBtn.classList.toggle("active", state.modelTab.showBBox);
  if (bboxHelper) bboxHelper.visible = state.activeTab === "model" && state.modelTab.showBBox;
});

el.toggleWireBtn.addEventListener("click", () => {
  state.modelTab.wireframe = !state.modelTab.wireframe;
  el.toggleWireBtn.classList.toggle("active", state.modelTab.wireframe);
  applyModelWireframe(state.modelTab.wireframe);
});

el.wheelModeBtn?.addEventListener("click", () => {
  syncWheelMode(state.modelTab.wheelMoveMode === "object" ? "pan" : "object");
});

el.resetObjPosBtn?.addEventListener("click", () => {
  resetObjectOffset();
});

window.setWheelModeFromQt = (mode) => syncWheelMode(mode);
window.resetObjectOffsetFromQt = () => resetObjectOffset();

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
  if (state.activeTab === "material") {
    camera.near = 0.05;
    camera.far = 500;
    camera.updateProjectionMatrix();
    gridHelper.scale.set(1, 1, 1);
    camera.position.set(2.3, 1.45, 2.5);
    controls.target.set(0, 0.1, 0);
    controls.update();
  } else if (modelGroup.children.length > 1) {
    state.modelTab.wireframe = false;
    el.toggleWireBtn.classList.remove("active");
    applyModelWireframe(false);
    frameCameraToBox(new THREE.Box3().setFromObject(modelGroup));
  } else {
    camera.position.set(3.2, 2.0, 3.2);
    controls.target.set(0, 0.5, 0);
    controls.update();
  }
});

el.aoSlider.addEventListener("input", () => {
  state.materialTab.aoFactor = parseFloat(el.aoSlider.value);
  el.aoVal.textContent = state.materialTab.aoFactor.toFixed(2);
  updateLiveShaderUniforms();
});

el.nrmSlider.addEventListener("input", () => {
  state.materialTab.normalStrength = parseFloat(el.nrmSlider.value);
  el.nrmVal.textContent = state.materialTab.normalStrength.toFixed(2);
  updateLiveShaderUniforms();
});

el.tileSlider.addEventListener("input", () => {
  state.materialTab.tiling = parseInt(el.tileSlider.value, 10);
  el.tileVal.textContent = `${state.materialTab.tiling}x`;
  updateLiveShaderUniforms();
});

el.flipNormalY.addEventListener("change", () => {
  state.materialTab.flipNormalY = el.flipNormalY.checked;
  updateLiveShaderUniforms();
});

[el.useBumpAux, el.useCavity, el.useSpecular].forEach((chk) => {
  chk.addEventListener("change", () => {
    state.materialTab.useBumpAux = el.useBumpAux.checked;
    state.materialTab.useCavity = el.useCavity.checked;
    state.materialTab.useSpecular = el.useSpecular.checked;
    if (state.materialTab.selected) applyMaterialToViewport(state.materialTab.selected);
  });
});

el.placeAtCursorChk.addEventListener("change", () => {
  state.modelTab.placeAtCursor = el.placeAtCursorChk.checked;
});
el.skipGlassNormalChk.addEventListener("change", () => {
  state.modelTab.skipGlassNormalFix = el.skipGlassNormalChk.checked;
});
el.dedupMaterialsChk.addEventListener("change", () => {
  state.modelTab.deduplicateMaterials = el.dedupMaterialsChk.checked;
});

el.importBlenderBtn.addEventListener("click", async () => {
  if (state.activeTab === "material") {
    if (!state.materialTab.selected) return;
    el.actionStatus.textContent = "BlenderMCP(127.0.0.1:9877)로 재질 전송 중...";
    const res = await fetch("/api/blender/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(currentMaterialPayload()),
    });
    const data = await res.json();
    el.actionStatus.textContent = data.ok ? "Blender 재질 임포트 성공!" : (data.error || "전송 실패");
    return;
  }

  if (!state.modelTab.selected) return;
  el.actionStatus.textContent = "BlenderMCP(127.0.0.1:9877)로 오브젝트 반입 중...";
  const res = await fetch("/api/blender/import-object", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(currentObjectPayload()),
  });
  const data = await res.json();
  if (data.ok) {
    const count = (data.imported_objects || []).length;
    el.actionStatus.textContent = `오브젝트 추가 완료 (${count}개 → Imported_Assets)`;
    appendModelLog(`반입 완료: ${(data.imported_objects || []).join(", ") || state.modelTab.selected.filename}`);
    if (data.missing_textures && data.missing_textures.length > 0) {
      appendModelLog(`[WARN] 누락 텍스처 ${data.missing_textures.length}건`, true);
    }
  } else {
    const warnMsg = `[WARN] 브리지(127.0.0.1:9877) 미응답 — [bpy 노드 스크립트 보기 / 복사]를 사용해 수동 실행하세요.`;
    el.actionStatus.textContent = warnMsg;
    appendModelLog(warnMsg, true);
  }
});

el.viewScriptBtn.addEventListener("click", async () => {
  if (state.activeTab === "material") {
    if (!state.materialTab.selected) return;
    const res = await fetch("/api/blender/script", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(currentMaterialPayload()),
    });
    const data = await res.json();
    if (data.ok) {
      el.scriptCode.textContent = data.script;
      el.scriptModal.classList.remove("hidden");
    }
    return;
  }

  if (!state.modelTab.selected) return;
  const res = await fetch("/api/blender/object-script", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(currentObjectPayload()),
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

// Embedded PyQt6 Bridge API & URL initialization
window.previewModelFromQt = async (modelAsset) => {
  if (!modelAsset) return;
  if (state.activeTab !== "model") switchTab("model");
  state.modelTab.selected = modelAsset;
  await loadModelToViewport(modelAsset);
};

window.clearModelFromQt = () => {
  state.modelTab.selected = null;
  clearModelGroup();
  el.vpMatTitle.textContent = "선택된 모델 없음";
  el.vpMatMeta.textContent = "드래그: 회전 · 휠: 줌 · 우클릭: 이동";
};

window.setModelStatusFromQt = (title, meta) => {
  if (state.activeTab !== "model") switchTab("model");
  el.vpMatTitle.textContent = title || "선택된 모델 없음";
  el.vpMatMeta.textContent = meta || "드래그: 회전 · 휠: 줌 · 우클릭: 이동";
};

window.cancelModelLoadFromQt = (reqId) => {
  if (reqId === undefined || reqId === activeModelRequestId) {
    activeModelRequestId += 1;
    el.vpLoading.classList.add("hidden");
  }
};

window.resetViewerToStartFromQt = () => {
  activeModelRequestId += 1;
  el.vpLoading.classList.add("hidden");
  state.modelTab.selected = null;
  state.modelTab.wireframe = false;
  state.modelTab.sizeMetersText = "-";
  el.toggleWireBtn.classList.remove("active");
  clearModelGroup();
  el.vpMatTitle.textContent = "선택된 모델 없음";
  el.vpMatMeta.textContent = "드래그: 회전 · 휠: 줌 · 우클릭: 이동";
  el.modelSizeVal.textContent = "-";
  camera.near = 0.05;
  camera.far = 500;
  camera.updateProjectionMatrix();
  gridHelper.scale.set(1, 1, 1);
  camera.position.set(3.2, 2.0, 3.2);
  controls.target.set(0, 0.5, 0);
  controls.update();
};

const urlParams = new URLSearchParams(window.location.search);
if (urlParams.get("embed") === "qt") {
  document.body.classList.add("embed-qt");
}
if (urlParams.get("viewportOnly") === "1") {
  document.body.classList.add("viewport-only");
  resizeViewport();
}
if (urlParams.get("tab") === "model") {
  switchTab("model");
} else {
  // Auto-load sample materials on startup in material mode
  scanMaterialFolder("", true);
}
