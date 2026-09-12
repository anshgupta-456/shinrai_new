"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

export type CadModelFormat = "stl" | "glb";

type ViewPreset = "iso" | "top" | "front" | "right";

type Props = {
    modelUrl?: string | null;
    modelData?: ArrayBuffer | null;
    format?: CadModelFormat;
    empty: string;
    loading?: string;
    draft?: boolean;
    draftLabel?: string;
    controlsHint?: string;
    viewLabels?: {
        iso: string;
        top: string;
        front: string;
        right: string;
    };
};

function frameObject(camera: THREE.PerspectiveCamera, controls: OrbitControls, object: THREE.Object3D) {
    const box = new THREE.Box3().setFromObject(object);
    if (box.isEmpty()) return;
    const center = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z, 1);
    const dist = maxDim * 2.2;
    camera.position.set(center.x + dist * 0.62, center.y + dist * 0.38, center.z + dist * 0.62);
    controls.target.copy(center);
    camera.near = Math.max(maxDim / 200, 0.05);
    camera.far = Math.max(maxDim * 40, 2000);
    camera.updateProjectionMatrix();
    controls.update();
}

function applyViewPreset(camera: THREE.PerspectiveCamera, controls: OrbitControls, preset: ViewPreset, radius: number) {
    const target = controls.target.clone();
    const d = Math.max(radius, 40);
    switch (preset) {
        case "top":
            camera.position.set(target.x, target.y + d, target.z + 0.001);
            break;
        case "front":
            camera.position.set(target.x, target.y, target.z + d);
            break;
        case "right":
            camera.position.set(target.x + d, target.y, target.z);
            break;
        default:
            camera.position.set(target.x + d * 0.62, target.y + d * 0.38, target.z + d * 0.62);
            break;
    }
    camera.lookAt(target);
    controls.update();
}

export function FactoryCadViewport({
    modelUrl = null,
    modelData = null,
    format = "stl",
    empty,
    loading,
    draft = false,
    draftLabel,
    controlsHint,
    viewLabels,
}: Props) {
    const [loadState, setLoadState] = useState<"idle" | "loading" | "ready" | "error">("idle");
    const hostRef = useRef<HTMLDivElement>(null);
    const sceneRef = useRef<{
        camera: THREE.PerspectiveCamera;
        controls: OrbitControls;
        modelRadius: number;
    } | null>(null);

    useEffect(() => {
        const host = hostRef.current;
        if (!host) return;

        const scene = new THREE.Scene();
        // A steel-blue ground, not near-black. Sheet-metal parts render light grey and a
        // THIN one seen edge-on is a few pixels of grey on 0x0a0c10 — indistinguishable
        // from an empty viewport. An operator reported a 1394 x 654 x 4 plate as "not at
        // all visible"; it was there, and the background was the reason (2026-09-11).
        scene.background = new THREE.Color(0x16283d);
        scene.fog = new THREE.Fog(0x16283d, 400, 2400);

        const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 5000);
        camera.position.set(120, 80, 120);

        const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
        renderer.outputColorSpace = THREE.SRGBColorSpace;
        renderer.toneMapping = THREE.ACESFilmicToneMapping;
        renderer.toneMappingExposure = 1.05;
        renderer.shadowMap.enabled = true;
        renderer.shadowMap.type = THREE.PCFSoftShadowMap;
        host.appendChild(renderer.domElement);

        const controls = new OrbitControls(camera, renderer.domElement);
        controls.enableDamping = true;
        controls.dampingFactor = 0.08;
        controls.screenSpacePanning = true;
        controls.minDistance = 5;
        controls.maxDistance = 2500;
        controls.mouseButtons = {
            LEFT: THREE.MOUSE.ROTATE,
            MIDDLE: THREE.MOUSE.DOLLY,
            RIGHT: THREE.MOUSE.PAN,
        };

        const hemi = new THREE.HemisphereLight(0xdde8ff, 0x2a3a4d, 0.55);
        scene.add(hemi);
        const key = new THREE.DirectionalLight(0xffffff, 1.15);
        key.position.set(140, 180, 90);
        key.castShadow = true;
        scene.add(key);
        const fill = new THREE.DirectionalLight(0x8ab4ff, 0.35);
        fill.position.set(-120, 40, -80);
        scene.add(fill);

        const grid = new THREE.GridHelper(600, 60, 0x4e6d92, 0x2c4159);
        grid.position.y = -0.01;
        scene.add(grid);

        const axes = new THREE.AxesHelper(48);
        scene.add(axes);

        let modelGroup: THREE.Group | null = null;
        let modelRadius = 80;
        sceneRef.current = { camera, controls, modelRadius };

        const resize = () => {
            const { width, height } = host.getBoundingClientRect();
            if (width < 1 || height < 1) return;
            camera.aspect = width / height;
            camera.updateProjectionMatrix();
            renderer.setSize(width, height, false);
        };
        const ro = new ResizeObserver(resize);
        ro.observe(host);
        resize();

        let raf = 0;
        const tick = () => {
            raf = requestAnimationFrame(tick);
            controls.update();
            renderer.render(scene, camera);
        };
        tick();

        const disposeModel = () => {
            if (!modelGroup) return;
            modelGroup.traverse((child) => {
                if (child instanceof THREE.Mesh) {
                    child.geometry.dispose();
                    const mats = Array.isArray(child.material) ? child.material : [child.material];
                    mats.forEach((m) => m.dispose());
                }
            });
            scene.remove(modelGroup);
            modelGroup = null;
        };

        let cancelled = false;
        const loadModel = async () => {
            disposeModel();
            if (!modelData && !modelUrl) {
                setLoadState("idle");
                return;
            }
            setLoadState("loading");
            try {
                let buf: ArrayBuffer;
                if (modelData) {
                    buf = modelData;
                } else if (modelUrl) {
                    const res = await fetch(modelUrl);
                    if (!res.ok || cancelled) return;
                    buf = await res.arrayBuffer();
                } else {
                    return;
                }
                if (cancelled || buf.byteLength < 84) {
                    if (!cancelled) setLoadState("error");
                    return;
                }

                const group = new THREE.Group();
                if (format === "glb") {
                    const gltf = await new GLTFLoader().parseAsync(buf, "");
                    gltf.scene.traverse((child) => {
                        if (child instanceof THREE.Mesh) {
                            child.castShadow = true;
                            child.receiveShadow = true;
                            if (child.material instanceof THREE.MeshStandardMaterial) {
                                child.material.metalness = 0.15;
                                child.material.roughness = 0.62;
                            }
                        }
                    });
                    group.add(gltf.scene);
                } else {
                    const geom = new STLLoader().parse(buf);
                    geom.computeVertexNormals();
                    geom.center();
                    const mat = new THREE.MeshStandardMaterial({
                        color: draft ? 0x7eb8ff : 0xc8d4e0,
                        metalness: 0.22,
                        roughness: 0.48,
                        flatShading: false,
                        side: THREE.DoubleSide,
                    });
                    const mesh = new THREE.Mesh(geom, mat);
                    mesh.castShadow = true;
                    mesh.receiveShadow = true;
                    // OpenSCAD exports Z-up; Three.js is Y-up.
                    group.rotation.x = -Math.PI / 2;
                    group.add(mesh);
                }

                const box = new THREE.Box3().setFromObject(group);
                const size = box.getSize(new THREE.Vector3());
                modelRadius = Math.max(size.x, size.y, size.z, 1);
                sceneRef.current = { camera, controls, modelRadius };
                modelGroup = group;
                scene.add(group);
                frameObject(camera, controls, group);
                if (!cancelled) setLoadState("ready");
            } catch {
                if (!cancelled) setLoadState("error");
            }
        };
        void loadModel();

        return () => {
            cancelled = true;
            cancelAnimationFrame(raf);
            ro.disconnect();
            disposeModel();
            controls.dispose();
            renderer.dispose();
            host.removeChild(renderer.domElement);
            sceneRef.current = null;
        };
    }, [draft, format, modelData, modelUrl]);

    const onPreset = (preset: ViewPreset) => {
        const ctx = sceneRef.current;
        if (!ctx) return;
        applyViewPreset(ctx.camera, ctx.controls, preset, ctx.modelRadius);
    };

    if (!modelData && !modelUrl) {
        return (
            <div className="factory-cad-viewport factory-cad-viewport-empty">
                <p>{empty}</p>
            </div>
        );
    }

    return (
        <div className="factory-cad-viewport">
            {draft && draftLabel ? <div className="factory-cad-badge">{draftLabel}</div> : null}
            <div className="factory-cad-toolbar" role="toolbar" aria-label="View presets">
                <button type="button" className="factory-cad-tool" onClick={() => onPreset("iso")}>
                    {viewLabels?.iso ?? "Iso"}
                </button>
                <button type="button" className="factory-cad-tool" onClick={() => onPreset("top")}>
                    {viewLabels?.top ?? "Top"}
                </button>
                <button type="button" className="factory-cad-tool" onClick={() => onPreset("front")}>
                    {viewLabels?.front ?? "Front"}
                </button>
                <button type="button" className="factory-cad-tool" onClick={() => onPreset("right")}>
                    {viewLabels?.right ?? "Right"}
                </button>
            </div>
            <div ref={hostRef} className="factory-cad-canvas-host" aria-label="3D model viewport" />
            {loadState === "error" ? <p className="factory-cad-hud factory-cad-hud-error">{empty}</p> : null}
            {controlsHint && loadState !== "error" ? <p className="factory-cad-hud">{controlsHint}</p> : null}
            {loading && loadState === "loading" ? <p className="factory-cad-loading">{loading}</p> : null}
        </div>
    );
}
