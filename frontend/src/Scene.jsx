import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Edges, Line } from '@react-three/drei'
import { memo, useEffect, useMemo, useRef } from 'react'
import * as THREE from 'three'
import { stateColor } from './useSim.js'

// Simulation coordinates: x, y on the floor in metres, z up.
// Three.js coordinates: X = x, Y = up, Z = y. Everything is drawn at real scale.
const INK = '#4A4944'
const WOOD = '#D6B27A'
const CARTON = ['#DDAA6C', '#E8C08E']
const YELLOW = '#F5B301'

function Box({ p, s, c, edges = true }) {
  return (
    <mesh position={[p[0] + s[0] / 2, p[2] + s[2] / 2, p[1] + s[1] / 2]} castShadow receiveShadow>
      <boxGeometry args={[s[0], s[2], s[1]]} />
      <meshLambertMaterial color={c} />
      {edges && <Edges color={INK} threshold={15} />}
    </mesh>
  )
}

function Outline({ x, y, w, d, color = YELLOW, fill }) {
  const h = 0.02
  const pts = [[x, h, y], [x + w, h, y], [x + w, h, y + d], [x, h, y + d], [x, h, y]]
  return (
    <group>
      {fill && (
        <mesh position={[x + w / 2, 0.01, y + d / 2]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
          <planeGeometry args={[w, d]} />
          <meshLambertMaterial color={fill} />
        </mesh>
      )}
      <Line points={pts} color={color} lineWidth={2.5} />
    </group>
  )
}

function Lane({ a, b }) {
  return <Line points={[[a[0], 0.02, a[1]], [b[0], 0.02, b[1]]]} color={YELLOW} lineWidth={2} dashed dashSize={0.7} gapSize={0.5} />
}

function Pallet({ x, y, h = 0.9, v = 0 }) {
  return (
    <group>
      <Box p={[x, y, 0]} s={[1.2, 0.8, 0.14]} c={WOOD} />
      <Box p={[x + 0.06, y + 0.05, 0.14]} s={[1.08, 0.7, h]} c={CARTON[v % 2]} />
    </group>
  )
}

function ProductionLine({ y }) {
  return (
    <group>
      {[0, 1, 2].map((k) => {
        const x = 22.6 + k * 1.6
        return (
          <group key={k}>
            <Box p={[x + 0.1, y + 0.1, 0]} s={[0.12, 0.12, 0.55]} c="#888780" edges={false} />
            <Box p={[x + 1.3, y + 0.78, 0]} s={[0.12, 0.12, 0.55]} c="#888780" edges={false} />
            <Box p={[x, y, 0.55]} s={[1.55, 1, 0.2]} c="#3B7FC4" />
            <Box p={[x + 0.06, y + 0.08, 0.75]} s={[1.43, 0.84, 0.03]} c="#C9C7BE" edges={false} />
          </group>
        )
      })}
      <Box p={[27.4, y - 0.3, 0]} s={[1.8, 1.6, 2]} c="#E9E7E0" />
      <Box p={[27.4, y - 0.3, 2]} s={[1.8, 1.6, 0.12]} c="#5DCAA5" />
      <Box p={[23, y + 0.25, 0.78]} s={[0.6, 0.5, 0.4]} c={CARTON[0]} />
      <Box p={[25.2, y + 0.25, 0.78]} s={[0.6, 0.5, 0.4]} c={CARTON[1]} />
    </group>
  )
}

// Static building: drawn once per layout, not on every state update.
const Warehouse = memo(function Warehouse({ layout }) {
  const { w, d } = layout
  const grid = []
  for (let g = 5; g < w; g += 5) grid.push([[g, 0.005, 0], [g, 0.005, d]])
  for (let g = 5; g < d; g += 5) grid.push([[0, 0.005, g], [w, 0.005, g]])
  return (
    <group>
      <mesh position={[w / 2, 0, d / 2]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <planeGeometry args={[w, d]} />
        <meshLambertMaterial color="#EDEBE5" />
      </mesh>
      <Box p={[0, -0.25, 0]} s={[w, 0.25, 3]} c="#F6F5F1" />
      <Box p={[-0.25, -0.25, 0]} s={[0.25, d + 0.25, 3]} c="#E9E7E0" />
      <Box p={[2.5, -0.02, 0]} s={[3, 0.04, 2.4]} c="#C9D6E2" />
      {grid.map((pts, i) => <Line key={i} points={pts} color="#DAD8D0" lineWidth={1} />)}

      <Outline {...layout.goods_in} />
      <Outline {...layout.dispatch} />
      <Outline {...layout.charge_zone} fill="#FAEEDA" />
      {layout.rows.map((r, i) => <Outline key={i} {...r} />)}
      <Lane a={[1, layout.main_y]} b={[w - 1, layout.main_y]} />
      {layout.v_lanes.map((x) => <Lane key={x} a={[x, 1.5]} b={[x, layout.main_y]} />)}

      {layout.slots.filter((s) => s.full).map((s, i) => <Pallet key={i} {...s} />)}
      {layout.goods_in.pallets.map(([x, y], i) => <Pallet key={i} x={x} y={y} h={[1.2, 0.9, 0.6][i % 3]} v={i} />)}
      {layout.dispatch.pallets.map(([x, y], i) => <Pallet key={i} x={x} y={y} h={[0.9, 1.2, 0.6][i % 3]} v={i + 1} />)}
      {layout.lines.map((l, i) => (
        <group key={i}>
          <ProductionLine y={l.y} />
          <Outline x={l.pad[0] - 0.85} y={l.pad[1] - 0.7} w={1.7} d={1.4} color="#7F77DD" fill="#EEEDFE" />
        </group>
      ))}
      {layout.chargers.map(([x, y], i) => (
        <group key={i}>
          <Box p={[x - 0.31, y + 0.95, 0]} s={[0.62, 0.3, 0.6]} c="#FFFFFF" />
          <Box p={[x - 0.2, y + 0.9, 0.12]} s={[0.4, 0.05, 0.1]} c="#378ADD" edges={false} />
        </group>
      ))}
    </group>
  )
})

function Part({ s, y, c, basic = false, edges = true }) {
  return (
    <mesh position={[0, y, 0]} castShadow>
      <boxGeometry args={s} />
      {basic ? <meshBasicMaterial color={c} /> : <meshLambertMaterial color={c} />}
      {edges && <Edges color={INK} threshold={15} />}
    </mesh>
  )
}

// Name and battery pill above a robot, drawn on a small canvas and shown as a sprite
// so it always faces the camera and is never hidden behind a load.
function Label({ text, color, y }) {
  const tex = useMemo(() => {
    const c = document.createElement('canvas')
    c.width = 256
    c.height = 72
    const t = new THREE.CanvasTexture(c)
    t.colorSpace = THREE.SRGBColorSpace
    return t
  }, [])
  useEffect(() => {
    const c = tex.image
    const g = c.getContext('2d')
    g.clearRect(0, 0, c.width, c.height)
    g.beginPath()
    g.roundRect(4, 4, c.width - 8, c.height - 8, 32)
    g.fillStyle = '#FFFFFF'
    g.fill()
    g.lineWidth = 5
    g.strokeStyle = color
    g.stroke()
    g.fillStyle = color
    g.font = '600 36px Inter, "Segoe UI", system-ui, sans-serif'
    g.textAlign = 'center'
    g.textBaseline = 'middle'
    g.fillText(text, c.width / 2, c.height / 2 + 2)
    tex.needsUpdate = true
  }, [tex, text, color])
  useEffect(() => () => tex.dispose(), [tex])
  return (
    <sprite position={[0, y, 0]} scale={[3.5, 0.98, 1]} renderOrder={10}>
      <spriteMaterial map={tex} depthTest={false} transparent />
    </sprite>
  )
}

// MiR600: 1350 x 910 x 322 mm. Moves smoothly between the positions the server sends.
function Robot({ r }) {
  const g = useRef()
  const target = useRef({ x: r.x, z: r.y, rot: -r.heading, placed: false })
  target.current.x = r.x
  target.current.z = r.y
  target.current.rot = -r.heading
  useFrame((_, dt) => {
    const o = g.current
    const t = target.current
    if (!o) return
    const far = Math.hypot(o.position.x - t.x, o.position.z - t.z) > 8
    if (!t.placed || far) {
      o.position.set(t.x, 0, t.z)
      o.rotation.y = t.rot
      t.placed = true
      return
    }
    const k = 1 - Math.exp(-14 * dt)
    o.position.x += (t.x - o.position.x) * k
    o.position.z += (t.z - o.position.z) * k
    const da = Math.atan2(Math.sin(t.rot - o.rotation.y), Math.cos(t.rot - o.rotation.y))
    o.rotation.y += da * k
  })
  const col = stateColor(r.state)
  const tall = r.load ? 2.3 : 1.25
  return (
    <group ref={g}>
      <mesh position={[0, 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <ringGeometry args={[1.0, 1.18, 40]} />
        <meshBasicMaterial color={col} transparent opacity={0.8} />
      </mesh>
      <Part s={[1.35, 0.2, 0.91]} y={0.1} c="#55544F" />
      <Part s={[1.37, 0.05, 0.93]} y={0.225} c={col} basic edges={false} />
      <Part s={[1.35, 0.072, 0.91]} y={0.286} c="#6F6E69" />
      {r.load === 'pallet' && (
        <>
          <Part s={[1.2, 0.14, 0.8]} y={0.48} c={WOOD} />
          <Part s={[1.1, 0.9, 0.7]} y={1.0} c={CARTON[0]} />
        </>
      )}
      {r.load === 'cart' && (
        <>
          <Part s={[1.15, 0.08, 0.75]} y={0.36} c="#B4B2A9" />
          <Part s={[1.07, 0.85, 0.67]} y={0.825} c="#FFFFFF" />
        </>
      )}
      <Label text={`R${r.id}  ${Math.round(r.soc)} %`} color={col} y={tall} />
    </group>
  )
}

// True isometric view: orthographic camera on the (1, 1, 1) diagonal.
function IsoCamera({ w, d }) {
  const { camera, size } = useThree()
  useEffect(() => {
    camera.position.set(w / 2 + 40, 40, d / 2 + 40)
    camera.lookAt(w / 2, 0.8, d / 2)
    const fitW = size.width / ((w + d) / Math.SQRT2 + 1.5)
    const fitH = size.height / ((w + d) / Math.sqrt(6) + 3.6)
    camera.zoom = Math.min(fitW, fitH)
    camera.updateProjectionMatrix()
  }, [camera, size, w, d])
  return null
}

function Lights({ w, d }) {
  const light = useRef()
  useEffect(() => {
    const l = light.current
    l.target.position.set(w / 2, 0, d / 2)
    l.target.updateMatrixWorld()
    const c = l.shadow.camera
    c.left = -26; c.right = 26; c.top = 26; c.bottom = -26; c.near = 1; c.far = 120
    c.updateProjectionMatrix()
  }, [w, d])
  return (
    <>
      <ambientLight intensity={1.55} />
      <directionalLight ref={light} position={[w / 2 - 14, 42, d / 2 + 24]} intensity={1.9} castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004} />
    </>
  )
}

// Constant objects: passing new ones on every render makes the canvas rebuild its camera.
const CAMERA = { near: 0.1, far: 400, position: [55, 40, 50] }
const GL = { antialias: true }
const DPR = [1, 2]

export default function Scene({ layout, robots }) {
  return (
    <Canvas orthographic shadows dpr={DPR} camera={CAMERA} gl={GL}>
      <color attach="background" args={['#F8F7F3']} />
      <IsoCamera w={layout.w} d={layout.d} />
      <Lights w={layout.w} d={layout.d} />
      <Warehouse layout={layout} />
      {robots.map((r) => <Robot key={r.id} r={r} />)}
    </Canvas>
  )
}
