<script setup lang="ts">
/**
 * 水主题粒子背景：
 * 气泡状粒子缓慢上浮 + 邻近粒子连线，模拟水体絮凝颗粒的视觉效果。
 * 纯 Canvas 实现，固定在内容层之下，不拦截鼠标事件。
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'

const canvasRef = ref<HTMLCanvasElement | null>(null)

interface Particle {
  x: number
  y: number
  radius: number
  speedY: number
  driftX: number
  phase: number
  alpha: number
}

let particles: Particle[] = []
let animationId = 0
let width = 0
let height = 0

const LINK_DISTANCE = 130
const PARTICLE_DENSITY = 1 / 16000 // 每 16000 px² 一个粒子

function createParticle(randomY = true): Particle {
  return {
    x: Math.random() * width,
    y: randomY ? Math.random() * height : height + 10,
    radius: 1 + Math.random() * 2.4,
    speedY: 0.15 + Math.random() * 0.45,
    driftX: (Math.random() - 0.5) * 0.25,
    phase: Math.random() * Math.PI * 2,
    alpha: 0.25 + Math.random() * 0.5
  }
}

function resize(canvas: HTMLCanvasElement) {
  width = window.innerWidth
  height = window.innerHeight
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  canvas.width = width * dpr
  canvas.height = height * dpr
  canvas.getContext('2d')?.setTransform(dpr, 0, 0, dpr, 0, 0)
  const count = Math.min(140, Math.floor(width * height * PARTICLE_DENSITY))
  particles = Array.from({ length: count }, () => createParticle(true))
}

function tick(ctx: CanvasRenderingContext2D, time: number) {
  ctx.clearRect(0, 0, width, height)

  for (const p of particles) {
    p.y -= p.speedY
    p.x += p.driftX + Math.sin(time / 1800 + p.phase) * 0.18
    if (p.y < -12) Object.assign(p, createParticle(false))
    if (p.x < -12) p.x = width + 10
    if (p.x > width + 12) p.x = -10
  }

  // 邻近粒子连线
  ctx.lineWidth = 0.6
  for (let i = 0; i < particles.length; i++) {
    for (let j = i + 1; j < particles.length; j++) {
      const a = particles[i]
      const b = particles[j]
      const dx = a.x - b.x
      const dy = a.y - b.y
      const dist = Math.hypot(dx, dy)
      if (dist < LINK_DISTANCE) {
        ctx.strokeStyle = `rgba(56, 189, 248, ${(1 - dist / LINK_DISTANCE) * 0.16})`
        ctx.beginPath()
        ctx.moveTo(a.x, a.y)
        ctx.lineTo(b.x, b.y)
        ctx.stroke()
      }
    }
  }

  // 发光气泡
  for (const p of particles) {
    const twinkle = 0.75 + Math.sin(time / 900 + p.phase) * 0.25
    ctx.beginPath()
    ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2)
    ctx.fillStyle = `rgba(103, 232, 249, ${p.alpha * twinkle})`
    ctx.shadowColor = 'rgba(34, 211, 238, 0.9)'
    ctx.shadowBlur = 6
    ctx.fill()
    ctx.shadowBlur = 0
  }

  animationId = requestAnimationFrame((t) => tick(ctx, t))
}

function handleResize() {
  if (canvasRef.value) resize(canvasRef.value)
}

onMounted(() => {
  const canvas = canvasRef.value
  if (!canvas) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  resize(canvas)
  animationId = requestAnimationFrame((t) => tick(ctx, t))
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  cancelAnimationFrame(animationId)
  window.removeEventListener('resize', handleResize)
})
</script>

<template>
  <canvas ref="canvasRef" class="particle-canvas" aria-hidden="true" />
</template>

<style scoped>
.particle-canvas {
  position: fixed;
  inset: 0;
  z-index: 0;
  pointer-events: none;
}
</style>
