/**
 * EQVisualizer - Cosmic Pulse Edition
 * Enhanced circular spectrum visualizer with particles, effects, and multiple modes
 */

// ============================================================
// STATE MANAGEMENT
// ============================================================

let ws = null;
let isRunning = false;
let selectedDeviceId = null;
let animationFrameId = null;

// Canvas elements
let canvas = null;
let ctx = null;
let offscreenCanvas = null;
let offscreenCtx = null;

// Audio data
let frequencyData = new Array(20).fill(0);
let smoothedData = new Array(20).fill(0);
let peakData = new Array(20).fill(0);

// Configuration
const config = {
    mode: 'circular',
    colorScheme: 'cosmic',
    sensitivity: 1.0,
    effects: {
        particles: false, // Disabled by default for cleaner look
        trails: true,
        mirror: false,
        bloom: true
    },
    smoothing: 0.3,
    peakDecay: 0.95
};

// Animation state
const state = {
    rotation: 0,
    rotationSpeed: 0.0006, // Reduced by 70% from 0.002
    time: 0,
    bassEnergy: 0,
    midEnergy: 0,
    trebleEnergy: 0,
    overallEnergy: 0,
    lastBeatTime: 0,
    beatIntensity: 0
};

// ============================================================
// COLOR SCHEMES
// ============================================================

const colorSchemes = {
    cosmic: {
        bass: { h: 0.83, s: 0.8 },      // Purple
        mid: { h: 0.65, s: 0.7 },       // Blue
        treble: { h: 0.55, s: 0.6 },    // Cyan
        bg: '#0a0a0a',
        center: { h: 0.75, s: 0.9 }
    },
    fire: {
        bass: { h: 0.0, s: 0.9 },       // Red
        mid: { h: 0.08, s: 0.85 },      // Orange
        treble: { h: 0.15, s: 0.8 },    // Yellow
        bg: '#0f0505',
        center: { h: 0.05, s: 1.0 }
    },
    ocean: {
        bass: { h: 0.55, s: 0.8 },      // Cyan
        mid: { h: 0.6, s: 0.7 },        // Light blue
        treble: { h: 0.65, s: 0.6 },    // Blue
        bg: '#030a0f',
        center: { h: 0.58, s: 0.85 }
    },
    forest: {
        bass: { h: 0.25, s: 0.7 },      // Green
        mid: { h: 0.35, s: 0.75 },      // Lime
        treble: { h: 0.45, s: 0.6 },    // Teal
        bg: '#050f05',
        center: { h: 0.33, s: 0.8 }
    },
    mono: {
        bass: { h: 0.0, s: 0.0 },       // White
        mid: { h: 0.0, s: 0.0 },        // White
        treble: { h: 0.0, s: 0.0 },     // White
        bg: '#0a0a0a',
        center: { h: 0.75, s: 0.5 }     // Slight purple tint for center
    }
};

// ============================================================
// BEAT DETECTOR CLASS
// ============================================================

class BeatDetector {
    constructor() {
        this.threshold = 1.25; // Slightly lower threshold for more responsive detection
        this.minTimeBetweenBeats = 80; // Slightly faster for more responsiveness
        this.energyHistory = [];
        this.historySize = 43; // ~1 second at 60fps
        this.lastBeatTime = 0;
        this.lastBeatIntensity = 0;
    }

    detect(bassEnergy, currentTime) {
        // Add to energy history
        this.energyHistory.push(bassEnergy);
        if (this.energyHistory.length > this.historySize) {
            this.energyHistory.shift();
        }

        // Calculate average energy
        const avgEnergy = this.energyHistory.reduce((a, b) => a + b, 0) / this.energyHistory.length;

        // Check if current energy exceeds threshold
        const timeSinceLastBeat = currentTime - this.lastBeatTime;
        const energyRatio = bassEnergy / (avgEnergy + 0.01); // Prevent division by zero
        const isBeat = bassEnergy > avgEnergy * this.threshold &&
                       timeSinceLastBeat > this.minTimeBetweenBeats;

        if (isBeat) {
            this.lastBeatTime = currentTime;
            // Enhanced intensity calculation with wider range
            const intensity = Math.min(Math.max((energyRatio - 1) * 2.5, 0), 1);
            this.lastBeatIntensity = intensity;
            return {
                detected: true,
                intensity: intensity,
                isHardHit: intensity > 0.7 // Flag for particularly strong bass hits
            };
        }

        return { detected: false, intensity: 0, isHardHit: false };
    }

    reset() {
        this.energyHistory = [];
        this.lastBeatTime = 0;
        this.lastBeatIntensity = 0;
    }
}

// ============================================================
// PARTICLE SYSTEM CLASS
// ============================================================

class ParticleSystem {
    constructor(maxParticles = 500) {
        this.maxParticles = maxParticles;
        this.particles = [];
        this.pool = [];

        // Pre-create particle pool
        for (let i = 0; i < maxParticles; i++) {
            this.pool.push(this.createParticle());
        }
    }

    createParticle() {
        return {
            x: 0,
            y: 0,
            vx: 0,
            vy: 0,
            life: 0,
            maxLife: 1,
            size: 2,
            color: { r: 255, g: 255, b: 255 },
            alpha: 1,
            type: 'default'
        };
    }

    spawn(x, y, count, options = {}) {
        const {
            vMin = 1,
            vMax = 5,
            life = 60,
            size = 2,
            color = { r: 255, g: 255, b: 255 },
            type = 'default',
            angle = null,
            spread = Math.PI * 2
        } = options;

        for (let i = 0; i < count && this.particles.length < this.maxParticles; i++) {
            let particle;

            // Reuse from pool if available
            if (this.pool.length > 0) {
                particle = this.pool.pop();
            } else {
                particle = this.createParticle();
            }

            // Initialize particle
            const baseAngle = angle !== null ? angle : Math.random() * Math.PI * 2;
            const particleAngle = baseAngle + (Math.random() - 0.5) * spread;
            const speed = vMin + Math.random() * (vMax - vMin);

            particle.x = x;
            particle.y = y;
            particle.vx = Math.cos(particleAngle) * speed;
            particle.vy = Math.sin(particleAngle) * speed;
            particle.life = life;
            particle.maxLife = life;
            particle.size = size * (0.5 + Math.random() * 0.5);
            particle.color = color;
            particle.alpha = 1;
            particle.type = type;

            this.particles.push(particle);
        }
    }

    update(centerX, centerY) {
        for (let i = this.particles.length - 1; i >= 0; i--) {
            const p = this.particles[i];

            // Update position
            p.x += p.vx;
            p.y += p.vy;

            // Apply slight gravity toward center for some particle types
            if (p.type === 'attract') {
                const dx = centerX - p.x;
                const dy = centerY - p.y;
                const dist = Math.sqrt(dx * dx + dy * dy);
                if (dist > 1) {
                    p.vx += (dx / dist) * 0.1;
                    p.vy += (dy / dist) * 0.1;
                }
            }

            // Apply friction
            p.vx *= 0.98;
            p.vy *= 0.98;

            // Update life
            p.life--;
            p.alpha = p.life / p.maxLife;

            // Remove dead particles
            if (p.life <= 0) {
                this.pool.push(p);
                this.particles.splice(i, 1);
            }
        }
    }

    draw(ctx) {
        for (const p of this.particles) {
            ctx.save();
            ctx.globalAlpha = p.alpha;
            ctx.fillStyle = `rgb(${p.color.r}, ${p.color.g}, ${p.color.b})`;

            // Add glow for larger particles
            if (p.size > 2) {
                ctx.shadowColor = `rgb(${p.color.r}, ${p.color.g}, ${p.color.b})`;
                ctx.shadowBlur = p.size * 2;
            }

            ctx.beginPath();
            ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
            ctx.fill();
            ctx.restore();
        }
    }

    clear() {
        // Return all particles to pool
        this.pool.push(...this.particles);
        this.particles = [];
    }
}

// ============================================================
// SHOCKWAVE EFFECT
// ============================================================

class Shockwave {
    constructor(x, y, maxRadius, color) {
        this.x = x;
        this.y = y;
        this.radius = 0;
        this.maxRadius = maxRadius;
        this.life = 1;
        this.color = color;
        this.thickness = 4; // Thicker line
    }

    update() {
        this.radius += (this.maxRadius - this.radius) * 0.18; // Faster expansion
        this.life -= 0.015; // Slower fade
        return this.life > 0;
    }

    draw(ctx) {
        ctx.save();
        ctx.globalAlpha = this.life * 0.8; // More visible
        ctx.strokeStyle = `rgb(${this.color.r}, ${this.color.g}, ${this.color.b})`;
        ctx.lineWidth = this.thickness;
        ctx.shadowColor = `rgb(${this.color.r}, ${this.color.g}, ${this.color.b})`;
        ctx.shadowBlur = 15; // More glow
        ctx.beginPath();
        ctx.arc(this.x, this.y, this.radius, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
    }
}


// ============================================================
// GLOBAL INSTANCES
// ============================================================

const beatDetector = new BeatDetector();
const particleSystem = new ParticleSystem(500);
const shockwaves = [];

// ============================================================
// INITIALIZATION
// ============================================================

window.addEventListener('DOMContentLoaded', () => {
    console.log('[VISUALIZER] Initializing Cosmic Pulse...');

    // Get DOM elements
    canvas = document.getElementById('visualizer-canvas');
    ctx = canvas.getContext('2d', { alpha: false });

    // Create offscreen canvas for bloom effect
    offscreenCanvas = document.createElement('canvas');
    offscreenCtx = offscreenCanvas.getContext('2d', { alpha: false });

    // Set canvas size
    resizeCanvas();
    window.addEventListener('resize', resizeCanvas);

    // Load devices
    loadDevices();

    // Setup event listeners
    setupEventListeners();

    // Start rendering loop
    renderLoop();

    console.log('[VISUALIZER] Cosmic Pulse initialized successfully');
});

// ============================================================
// UTILITY FUNCTIONS
// ============================================================

function resizeCanvas() {
    const rect = canvas.getBoundingClientRect();
    canvas.width = rect.width * window.devicePixelRatio;
    canvas.height = rect.height * window.devicePixelRatio;
    ctx.scale(window.devicePixelRatio, window.devicePixelRatio);

    offscreenCanvas.width = canvas.width;
    offscreenCanvas.height = canvas.height;
    offscreenCtx.scale(window.devicePixelRatio, window.devicePixelRatio);
}

function hsvToRgb(h, s, v) {
    let r, g, b;
    const i = Math.floor(h * 6);
    const f = h * 6 - i;
    const p = v * (1 - s);
    const q = v * (1 - f * s);
    const t = v * (1 - (1 - f) * s);

    switch (i % 6) {
        case 0: r = v; g = t; b = p; break;
        case 1: r = q; g = v; b = p; break;
        case 2: r = p; g = v; b = t; break;
        case 3: r = p; g = q; b = v; break;
        case 4: r = t; g = p; b = v; break;
        case 5: r = v; g = p; b = q; break;
    }

    return {
        r: Math.round(r * 255),
        g: Math.round(g * 255),
        b: Math.round(b * 255)
    };
}

function getColorForFrequency(index, amplitude, scheme) {
    const colors = colorSchemes[scheme];
    let colorData;

    // Determine which frequency range
    if (index < 5) {
        colorData = colors.bass;
    } else if (index < 15) {
        colorData = colors.mid;
    } else {
        colorData = colors.treble;
    }

    // Increase brightness with amplitude
    const v = 0.6 + amplitude * 0.4;
    return hsvToRgb(colorData.h, colorData.s, v);
}

function polarToCartesian(centerX, centerY, radius, angle) {
    return {
        x: centerX + radius * Math.cos(angle),
        y: centerY + radius * Math.sin(angle)
    };
}

// ============================================================
// API & WEBSOCKET
// ============================================================

async function loadDevices() {
    try {
        const response = await fetch('/api/devices');
        const data = await response.json();

        const deviceSelect = document.getElementById('device-select');
        deviceSelect.innerHTML = '';

        if (data.devices && data.devices.length > 0) {
            const defaultOption = document.createElement('option');
            defaultOption.value = '';
            defaultOption.textContent = 'System Default';
            deviceSelect.appendChild(defaultOption);

            data.devices.forEach(device => {
                const option = document.createElement('option');
                option.value = device.id;
                option.textContent = `${device.name} (${device.input_channels} ch)`;
                deviceSelect.appendChild(option);
            });

            console.log(`[VISUALIZER] Loaded ${data.devices.length} audio devices`);
        } else {
            deviceSelect.innerHTML = '<option value="">No devices found</option>';
            console.warn('[VISUALIZER] No audio input devices found');
        }
    } catch (error) {
        console.error('[VISUALIZER] Error loading devices:', error);
        const deviceSelect = document.getElementById('device-select');
        deviceSelect.innerHTML = '<option value="">Error loading devices</option>';
    }
}

async function startCapture() {
    const startStopBtn = document.getElementById('start-stop-btn');

    try {
        startStopBtn.disabled = true;
        startStopBtn.textContent = 'Starting...';

        const response = await fetch('/api/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ device_id: selectedDeviceId })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Failed to start capture');
        }

        const result = await response.json();
        console.log('[VISUALIZER] Capture started:', result);

        connectWebSocket();

        isRunning = true;
        startStopBtn.textContent = 'Stop';
        startStopBtn.disabled = false;

    } catch (error) {
        console.error('[VISUALIZER] Error starting capture:', error);
        alert(`Error starting capture: ${error.message}`);
        startStopBtn.textContent = 'Start';
        startStopBtn.disabled = false;
    }
}

async function stopCapture() {
    const startStopBtn = document.getElementById('start-stop-btn');

    try {
        startStopBtn.disabled = true;
        startStopBtn.textContent = 'Stopping...';

        if (ws) {
            ws.close();
            ws = null;
        }

        const response = await fetch('/api/stop', { method: 'POST' });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Failed to stop capture');
        }

        console.log('[VISUALIZER] Capture stopped');

        isRunning = false;
        startStopBtn.textContent = 'Start';
        startStopBtn.disabled = false;

        // Clear visualization
        frequencyData.fill(0);
        smoothedData.fill(0);
        peakData.fill(0);
        particleSystem.clear();
        beatDetector.reset();

    } catch (error) {
        console.error('[VISUALIZER] Error stopping capture:', error);
        alert(`Error stopping capture: ${error.message}`);
        startStopBtn.textContent = 'Stop';
        startStopBtn.disabled = false;
    }
}

function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/fft`;

    console.log('[WEBSOCKET] Connecting to:', wsUrl);

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        console.log('[WEBSOCKET] Connected');
    };

    ws.onmessage = (event) => {
        try {
            const data = JSON.parse(event.data);
            if (Array.isArray(data) && data.length === 20) {
                frequencyData = data;
            }
        } catch (error) {
            console.error('[WEBSOCKET] Error parsing data:', error);
        }
    };

    ws.onerror = (error) => {
        console.error('[WEBSOCKET] Error:', error);
    };

    ws.onclose = () => {
        console.log('[WEBSOCKET] Disconnected');
        if (isRunning) {
            console.log('[WEBSOCKET] Attempting to reconnect...');
            setTimeout(connectWebSocket, 1000);
        }
    };
}

// ============================================================
// EVENT LISTENERS
// ============================================================

function setupEventListeners() {
    // Start/Stop button
    document.getElementById('start-stop-btn').addEventListener('click', () => {
        if (isRunning) {
            stopCapture();
        } else {
            startCapture();
        }
    });

    // Device selection
    document.getElementById('device-select').addEventListener('change', (e) => {
        const value = e.target.value;
        selectedDeviceId = value ? parseInt(value) : null;
        console.log('[VISUALIZER] Selected device:', selectedDeviceId);
    });

    // Mode selection
    document.getElementById('mode-select').addEventListener('change', (e) => {
        config.mode = e.target.value;
        console.log('[VISUALIZER] Mode changed to:', config.mode);
    });

    // Color scheme selection
    document.getElementById('color-scheme-select').addEventListener('change', (e) => {
        config.colorScheme = e.target.value;
        console.log('[VISUALIZER] Color scheme changed to:', config.colorScheme);
    });

    // Effect toggles
    document.getElementById('particles-toggle').addEventListener('change', (e) => {
        config.effects.particles = e.target.checked;
        if (!e.target.checked) particleSystem.clear();
    });

    document.getElementById('trails-toggle').addEventListener('change', (e) => {
        config.effects.trails = e.target.checked;
    });

    document.getElementById('mirror-toggle').addEventListener('change', (e) => {
        config.effects.mirror = e.target.checked;
    });

    document.getElementById('bloom-toggle').addEventListener('change', (e) => {
        config.effects.bloom = e.target.checked;
    });

    // Sensitivity slider
    const sensitivitySlider = document.getElementById('sensitivity-slider');
    const sensitivityValue = document.getElementById('sensitivity-value');

    sensitivitySlider.addEventListener('input', (e) => {
        config.sensitivity = parseFloat(e.target.value);
        sensitivityValue.textContent = config.sensitivity.toFixed(1);
    });

    // Fullscreen button
    document.getElementById('fullscreen-btn').addEventListener('click', toggleFullscreen);

    // Keyboard shortcuts
    document.addEventListener('keydown', (e) => {
        if (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT') return;

        switch (e.key.toLowerCase()) {
            case ' ':
                e.preventDefault();
                document.getElementById('start-stop-btn').click();
                break;
            case 'f':
                e.preventDefault();
                toggleFullscreen();
                break;
            case 'm':
                e.preventDefault();
                const mirrorToggle = document.getElementById('mirror-toggle');
                mirrorToggle.checked = !mirrorToggle.checked;
                config.effects.mirror = mirrorToggle.checked;
                break;
            case '1':
                document.getElementById('color-scheme-select').value = 'cosmic';
                config.colorScheme = 'cosmic';
                break;
            case '2':
                document.getElementById('color-scheme-select').value = 'fire';
                config.colorScheme = 'fire';
                break;
            case '3':
                document.getElementById('color-scheme-select').value = 'ocean';
                config.colorScheme = 'ocean';
                break;
            case '4':
                document.getElementById('color-scheme-select').value = 'forest';
                config.colorScheme = 'forest';
                break;
            case '5':
                document.getElementById('color-scheme-select').value = 'mono';
                config.colorScheme = 'mono';
                break;
        }
    });
}

function toggleFullscreen() {
    if (!document.fullscreenElement) {
        canvas.parentElement.requestFullscreen().catch(err => {
            console.error('Error attempting to enable fullscreen:', err);
        });
    } else {
        document.exitFullscreen();
    }
}

// ============================================================
// RENDERING - MAIN LOOP
// ============================================================

function renderLoop() {
    const rect = canvas.getBoundingClientRect();
    const width = rect.width;
    const height = rect.height;
    const centerX = width / 2;
    const centerY = height / 2;

    // Update time
    state.time += 1;

    // Apply smoothing to frequency data
    for (let i = 0; i < 20; i++) {
        const targetValue = frequencyData[i] * config.sensitivity;
        smoothedData[i] = smoothedData[i] * (1 - config.smoothing) + targetValue * config.smoothing;

        // Update peaks
        if (smoothedData[i] > peakData[i]) {
            peakData[i] = smoothedData[i];
        } else {
            peakData[i] *= config.peakDecay;
        }
    }

    // Calculate energy levels
    state.bassEnergy = smoothedData.slice(0, 5).reduce((a, b) => a + b, 0) / 5;
    state.midEnergy = smoothedData.slice(5, 15).reduce((a, b) => a + b, 0) / 10;
    state.trebleEnergy = smoothedData.slice(15, 20).reduce((a, b) => a + b, 0) / 5;
    state.overallEnergy = smoothedData.reduce((a, b) => a + b, 0) / 20;

    // Beat detection
    const beat = beatDetector.detect(state.bassEnergy, state.time * (1000 / 60));
    if (beat.detected && config.effects.particles) {
        state.beatIntensity = beat.intensity;
        handleBeat(centerX, centerY, beat.intensity);
    } else {
        state.beatIntensity *= 0.9;
    }

    // Update rotation speed based on energy - reduced by 70% for subtler motion
    state.rotationSpeed = 0.0006 + state.bassEnergy * 0.008 + state.beatIntensity * 0.005;
    state.rotation += state.rotationSpeed;

    // Update particles
    if (config.effects.particles) {
        particleSystem.update(centerX, centerY);

        // Spawn ambient particles
        if (state.time % 5 === 0 && isRunning) {
            const color = hsvToRgb(
                colorSchemes[config.colorScheme].center.h,
                colorSchemes[config.colorScheme].center.s,
                0.8
            );
            particleSystem.spawn(
                centerX + (Math.random() - 0.5) * 100,
                centerY + (Math.random() - 0.5) * 100,
                1,
                {
                    vMin: 0.2,
                    vMax: 0.5,
                    life: 120,
                    size: 1,
                    color: color,
                    type: 'attract'
                }
            );
        }
    }

    // Update shockwaves
    for (let i = shockwaves.length - 1; i >= 0; i--) {
        if (!shockwaves[i].update()) {
            shockwaves.splice(i, 1);
        }
    }

    // Render
    if (config.mode === 'circular') {
        renderCircular(width, height, centerX, centerY);
    } else if (config.mode === 'pulsegrid') {
        renderPulseGrid(width, height, centerX, centerY);
    } else {
        renderLinear(width, height);
    }

    // Continue loop
    animationFrameId = requestAnimationFrame(renderLoop);
}

// ============================================================
// RENDERING - CIRCULAR MODE
// ============================================================

function renderCircular(width, height, centerX, centerY) {
    const scheme = colorSchemes[config.colorScheme];

    // Clear canvas with trail effect or solid background
    if (config.effects.trails) {
        ctx.fillStyle = scheme.bg + '20'; // Lighter trail for cleaner look
        ctx.fillRect(0, 0, width, height);
    } else {
        ctx.fillStyle = scheme.bg;
        ctx.fillRect(0, 0, width, height);
    }

    // Draw shockwaves (from beat detection)
    for (const shockwave of shockwaves) {
        shockwave.draw(ctx);
    }

    // Calculate sizes - three distinct rings
    const maxRadius = Math.min(width, height) * 0.42;

    // Bass ring (innermost, frequencies 0-6)
    const bassRingRadius = maxRadius * 0.25;
    const bassMaxLength = maxRadius * 0.22;

    // Mid ring (middle, frequencies 7-14)
    const midRingRadius = maxRadius * 0.52;
    const midMaxLength = maxRadius * 0.28;

    // Treble ring (outer, frequencies 15-19)
    const trebleRingRadius = maxRadius * 0.85;
    const trebleMaxLength = maxRadius * 0.15;

    // Beat-reactive expansion for whole visualization
    const beatExpansion = 1 + state.beatIntensity * 0.15;

    // Draw treble ring (outermost, fastest rotation)
    drawFineLineRing(centerX, centerY, trebleRingRadius * beatExpansion, trebleMaxLength, 15, 19, state.rotation * 1.3, 'treble');

    // Draw mid ring (middle layer, moderate rotation)
    drawFineLineRing(centerX, centerY, midRingRadius * beatExpansion, midMaxLength, 7, 14, state.rotation * 0.8, 'mid');

    // Draw bass ring (innermost, slowest rotation)
    drawFineLineRing(centerX, centerY, bassRingRadius * beatExpansion, bassMaxLength, 0, 6, -state.rotation * 0.5, 'bass');

    // Draw geometric center
    drawGeometricCenter(centerX, centerY, maxRadius * 0.15);

    // Draw particles
    if (config.effects.particles) {
        particleSystem.draw(ctx);
    }

    // Draw mirror effect
    if (config.effects.mirror) {
        applyMirrorEffect(width, height, centerX, centerY);
    }
}

function drawFineLineRing(centerX, centerY, startRadius, maxLength, startIdx, endIdx, rotation, freqRange) {
    const count = endIdx - startIdx + 1;
    const angleStep = (Math.PI * 2) / count;
    const isBassRing = freqRange === 'bass';

    for (let i = 0; i < count; i++) {
        const dataIdx = startIdx + i;
        const amplitude = smoothedData[dataIdx];

        // Skip very quiet frequencies to reduce clutter
        if (amplitude < 0.05) continue;

        const angle = rotation + i * angleStep;

        // Add bass kick boost
        const bassBoost = isBassRing ? state.beatIntensity * 0.25 : 0;
        const lineLength = (amplitude + bassBoost) * maxLength;

        // Get color
        const color = getColorForFrequency(dataIdx, amplitude, config.colorScheme);

        // Draw thin radial line
        ctx.save();
        ctx.translate(centerX, centerY);
        ctx.rotate(angle);

        // Fine line style (1-2px width based on amplitude)
        ctx.strokeStyle = `rgba(${color.r}, ${color.g}, ${color.b}, ${0.7 + amplitude * 0.3})`;
        ctx.lineWidth = isBassRing ? (1.2 + amplitude * 1.5) : (0.8 + amplitude * 1);
        ctx.lineCap = 'round';

        // Selective glow - only for strong frequencies
        if (config.effects.bloom && amplitude > 0.5) {
            ctx.shadowColor = `rgb(${color.r}, ${color.g}, ${color.b})`;
            const glowIntensity = isBassRing ? (8 + amplitude * 12) : (5 + amplitude * 8);
            ctx.shadowBlur = glowIntensity;
        }

        // Draw the line from ring outward
        ctx.beginPath();
        ctx.moveTo(0, startRadius);
        ctx.lineTo(0, startRadius + lineLength);
        ctx.stroke();

        // Reset shadow
        ctx.shadowBlur = 0;

        // Optional: Draw subtle ring circle to connect all lines
        if (i === 0 && amplitude > 0.1) {
            ctx.strokeStyle = `rgba(${color.r}, ${color.g}, ${color.b}, 0.15)`;
            ctx.lineWidth = 0.5;
            ctx.beginPath();
            ctx.arc(0, 0, startRadius, 0, Math.PI * 2);
            ctx.stroke();
        }

        ctx.restore();

        // Spawn particles only on strong beats and high amplitude
        if (config.effects.particles && state.time % 4 === 0 && amplitude > 0.6 && state.beatIntensity > 0.4) {
            const pos = polarToCartesian(centerX, centerY, startRadius + lineLength, angle);
            particleSystem.spawn(pos.x, pos.y, 1, {
                vMin: 0.5,
                vMax: 1.2,
                life: 25,
                size: 1,
                color: color,
                angle: angle,
                spread: Math.PI / 6
            });
        }
    }
}

function drawGeometricCenter(centerX, centerY, baseSize) {
    const scheme = colorSchemes[config.colorScheme];
    const centerColor = hsvToRgb(scheme.center.h, scheme.center.s, 0.95);

    // Beat-reactive size
    const size = baseSize * (0.8 + state.bassEnergy * 0.4 + state.beatIntensity * 0.3);

    // Draw hexagonal core (geometric, not circular)
    const sides = 6;
    const angleStep = (Math.PI * 2) / sides;

    ctx.save();

    // Outer glow ring
    if (config.effects.bloom) {
        ctx.strokeStyle = `rgba(${centerColor.r}, ${centerColor.g}, ${centerColor.b}, 0.3)`;
        ctx.lineWidth = 2;
        ctx.shadowColor = `rgb(${centerColor.r}, ${centerColor.g}, ${centerColor.b})`;
        ctx.shadowBlur = 20 + state.beatIntensity * 25;

        ctx.beginPath();
        for (let i = 0; i <= sides; i++) {
            const angle = i * angleStep;
            const x = centerX + Math.cos(angle) * size * 1.4;
            const y = centerY + Math.sin(angle) * size * 1.4;
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.closePath();
        ctx.stroke();
    }

    // Main hexagon body
    ctx.fillStyle = `rgba(${centerColor.r}, ${centerColor.g}, ${centerColor.b}, 0.6)`;
    ctx.strokeStyle = `rgba(${centerColor.r}, ${centerColor.g}, ${centerColor.b}, 0.9)`;
    ctx.lineWidth = 1.5;
    ctx.shadowColor = `rgb(${centerColor.r}, ${centerColor.g}, ${centerColor.b})`;
    ctx.shadowBlur = 15;

    ctx.beginPath();
    for (let i = 0; i <= sides; i++) {
        const angle = i * angleStep + state.rotation * 0.3; // Slow rotation
        const x = centerX + Math.cos(angle) * size;
        const y = centerY + Math.sin(angle) * size;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Inner core - smaller triangle
    ctx.fillStyle = `rgba(255, 255, 255, ${0.7 + state.beatIntensity * 0.3})`;
    ctx.shadowColor = '#ffffff';
    ctx.shadowBlur = 12;

    ctx.beginPath();
    for (let i = 0; i <= 3; i++) {
        const angle = i * (Math.PI * 2 / 3) - state.rotation * 0.5; // Counter-rotate
        const x = centerX + Math.cos(angle) * size * 0.35;
        const y = centerY + Math.sin(angle) * size * 0.35;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.fill();

    ctx.restore();
}

function applyMirrorEffect(width, height, centerX, centerY) {
    // Create 4-way radial symmetry
    const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);

    ctx.save();

    // Draw mirrored copies
    ctx.translate(centerX, centerY);

    for (let i = 1; i < 4; i++) {
        ctx.rotate(Math.PI / 2);
        ctx.scale(-1, 1);
        ctx.globalAlpha = 0.5;
        ctx.drawImage(canvas, -centerX, -centerY);
        ctx.scale(-1, 1);
    }

    ctx.restore();
}

// ============================================================
// RENDERING - LINEAR MODE (GRID & NODES)
// ============================================================

function renderLinear(width, height) {
    const scheme = colorSchemes[config.colorScheme];

    // Clear canvas
    ctx.fillStyle = scheme.bg;
    ctx.fillRect(0, 0, width, height);

    // Layout Parameters
    // Aggressive fixed padding to ensure visibility regardless of screen width
    const paddingX = 80; 
    const paddingY = 40; 
    const effectiveWidth = width - (paddingX * 2);
    const effectiveHeight = height - (paddingY * 2);
    
    // Grid Parameters: -4 to +4 (9 lines)
    const gridLines = 9; 
    const lineSpacing = effectiveHeight / (gridLines - 1);

    // Draw Grid
    ctx.save();
    ctx.lineWidth = 1;
    ctx.font = '12px monospace';
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';

    for (let i = 0; i < gridLines; i++) {
        const y = paddingY + (i * lineSpacing);
        const value = 4 - i; // Top is +4, Bottom is -4
        
        // Draw grid line
        ctx.strokeStyle = value === 0 ? '#666' : '#333'; // Brighter zero line
        ctx.beginPath();
        ctx.moveTo(paddingX, y);
        ctx.lineTo(width - paddingX, y);
        ctx.stroke();
    }
    ctx.restore();

    // Calculate Node Positions
    const numPoints = 20;
    const pointSpacing = effectiveWidth / (numPoints - 1);
    const points = [];

    for (let i = 0; i < numPoints; i++) {
        let amplitude = smoothedData[i];
        
        // AGGRESSIVE BOOST
        // Multiply by 2.0 to ensure typical signals (0.3-0.6) hit the upper grid
        const boost = 2.0; 
        let scaledAmp = amplitude * boost;
        
        // Strict clamping to prevent any calculation from going off-grid
        scaledAmp = Math.max(0, Math.min(1, scaledAmp));
        
        // Map to Y
        const y = paddingY + (effectiveHeight * (1 - scaledAmp));
        const x = paddingX + (i * pointSpacing);
        
        points.push({
            x: x,
            y: y,
            amplitude: amplitude, // Keep original for color
            visualValue: (scaledAmp * 8) - 4,
            index: i
        });
    }

    // Draw Connections (Lines)
    if (points.length > 0) {
        ctx.save();
        const gradient = ctx.createLinearGradient(paddingX, 0, width - paddingX, 0);
        const c1 = getColorForFrequency(0, 0.8, config.colorScheme);
        const c2 = getColorForFrequency(19, 0.8, config.colorScheme);
        gradient.addColorStop(0, `rgb(${c1.r}, ${c1.g}, ${c1.b})`);
        gradient.addColorStop(1, `rgb(${c2.r}, ${c2.g}, ${c2.b})`);
        
        ctx.strokeStyle = gradient;
        ctx.lineWidth = 3;
        ctx.lineJoin = 'round';
        ctx.lineCap = 'round';
        
        ctx.beginPath();
        ctx.moveTo(points[0].x, points[0].y);
        for (let i = 1; i < points.length; i++) {
            ctx.lineTo(points[i].x, points[i].y);
        }
        ctx.stroke();
        
        // Bloom
        if (config.effects.bloom) {
            ctx.shadowColor = `rgb(${c1.r}, ${c1.g}, ${c1.b})`;
            ctx.shadowBlur = 15;
            ctx.stroke();
            ctx.shadowBlur = 0;
        }
        ctx.restore();
    }

    // Draw Nodes
    for (const p of points) {
        const color = getColorForFrequency(p.index, p.amplitude, config.colorScheme);
        
        ctx.save();
        ctx.fillStyle = `rgb(${color.r}, ${color.g}, ${color.b})`;
        
        // Node circle
        ctx.beginPath();
        ctx.arc(p.x, p.y, 6, 0, Math.PI * 2);
        ctx.fill();
        
        // Glow
        if (p.visualValue > 0 && config.effects.bloom) {
            ctx.shadowColor = `rgb(${color.r}, ${color.g}, ${color.b})`;
            ctx.shadowBlur = 12;
            ctx.fill();
            ctx.shadowBlur = 0;
        }
        
        // Center white dot
        ctx.fillStyle = '#ffffff';
        ctx.beginPath();
        ctx.arc(p.x, p.y, 2.5, 0, Math.PI * 2);
        ctx.fill();
        
        ctx.restore();
    }

    // Particles
    if (config.effects.particles) {
        particleSystem.draw(ctx);
        if (state.time % 4 === 0) {
            for (const p of points) {
                if (p.visualValue > 2) { 
                    const color = getColorForFrequency(p.index, p.amplitude, config.colorScheme);
                    particleSystem.spawn(p.x, p.y, 1, {
                        vMin: 1,
                        vMax: 3,
                        life: 25,
                        size: 1.5,
                        color: color,
                        spread: Math.PI / 2,
                        angle: -Math.PI / 2
                    });
                }
            }
        }
    }
}

// ============================================================
// RENDERING - PULSE GRID MODE
// ============================================================

function renderPulseGrid(width, height, centerX, centerY) {
    const scheme = colorSchemes[config.colorScheme];

    // Clear canvas
    ctx.fillStyle = scheme.bg;
    ctx.fillRect(0, 0, width, height);

    // Calculate energy bands
    const bassAvg = smoothedData.slice(0, 5).reduce((a, b) => a + b, 0) / 5;
    const midAvg = smoothedData.slice(5, 15).reduce((a, b) => a + b, 0) / 10;
    const trebleAvg = smoothedData.slice(15, 20).reduce((a, b) => a + b, 0) / 5;

    // Grid parameters
    const gridSize = 8; // Number of cells per side
    const maxCellSize = Math.min(width, height) / gridSize;
    const cellSpacing = 4;
    const actualCellSize = maxCellSize - cellSpacing;

    // Draw bass-driven expanding squares from center
    const numBassLayers = 4;
    for (let layer = numBassLayers - 1; layer >= 0; layer--) {
        const bassValue = smoothedData[layer] || 0;
        const layerSize = (layer + 1) * actualCellSize * 1.5;
        const expandedSize = layerSize * (1 + bassValue * 0.8 + state.beatIntensity * 0.4);

        const bassColor = getColorForFrequency(layer, bassValue, config.colorScheme);
        const alpha = 0.15 + bassValue * 0.4;

        ctx.save();
        ctx.globalAlpha = alpha;
        ctx.strokeStyle = `rgb(${bassColor.r}, ${bassColor.g}, ${bassColor.b})`;
        ctx.lineWidth = 2 + bassValue * 4;

        if (config.effects.bloom && bassValue > 0.3) {
            ctx.shadowColor = `rgb(${bassColor.r}, ${bassColor.g}, ${bassColor.b})`;
            ctx.shadowBlur = 10 + bassValue * 15;
        }

        // Draw rotating square
        ctx.translate(centerX, centerY);
        ctx.rotate(state.rotation * (layer % 2 === 0 ? 1 : -1) * 0.5);
        ctx.strokeRect(-expandedSize / 2, -expandedSize / 2, expandedSize, expandedSize);
        ctx.restore();
    }

    // Draw grid cells modulated by mid frequencies
    const gridOffsetX = (width - (gridSize * maxCellSize)) / 2;
    const gridOffsetY = (height - (gridSize * maxCellSize)) / 2;

    for (let row = 0; row < gridSize; row++) {
        for (let col = 0; col < gridSize; col++) {
            // Map this grid position to a frequency (mids mostly)
            const freqIndex = 5 + Math.floor(((row * gridSize + col) / (gridSize * gridSize)) * 10);
            const amplitude = smoothedData[freqIndex] || 0;

            if (amplitude < 0.05) continue; // Skip very quiet cells

            const x = gridOffsetX + col * maxCellSize + cellSpacing / 2;
            const y = gridOffsetY + row * maxCellSize + cellSpacing / 2;

            // Cell size based on amplitude
            const cellSize = actualCellSize * (0.3 + amplitude * 0.7);
            const cellX = x + (actualCellSize - cellSize) / 2;
            const cellY = y + (actualCellSize - cellSize) / 2;

            // Get color
            const color = getColorForFrequency(freqIndex, amplitude, config.colorScheme);

            ctx.save();
            ctx.fillStyle = `rgba(${color.r}, ${color.g}, ${color.b}, ${0.6 + amplitude * 0.4})`;

            if (config.effects.bloom && amplitude > 0.4) {
                ctx.shadowColor = `rgb(${color.r}, ${color.g}, ${color.b})`;
                ctx.shadowBlur = 5 + amplitude * 10;
            }

            ctx.fillRect(cellX, cellY, cellSize, cellSize);
            ctx.restore();
        }
    }

    // Draw treble-driven perimeter sparkles
    const numSparkles = 32;
    const sparkleRadius = Math.min(width, height) * 0.48;

    for (let i = 0; i < numSparkles; i++) {
        const angle = (i / numSparkles) * Math.PI * 2;
        const freqIndex = 15 + Math.floor((i / numSparkles) * 5);
        const amplitude = smoothedData[freqIndex] || 0;

        if (amplitude < 0.2) continue;

        const x = centerX + Math.cos(angle) * sparkleRadius;
        const y = centerY + Math.sin(angle) * sparkleRadius;
        const size = 2 + amplitude * 6;

        const color = getColorForFrequency(freqIndex, amplitude, config.colorScheme);

        ctx.save();
        ctx.fillStyle = `rgb(${color.r}, ${color.g}, ${color.b})`;
        ctx.globalAlpha = amplitude * 0.9;

        if (config.effects.bloom) {
            ctx.shadowColor = `rgb(${color.r}, ${color.g}, ${color.b})`;
            ctx.shadowBlur = 8;
        }

        ctx.beginPath();
        ctx.arc(x, y, size, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
    }

    // Draw central beat indicator
    const centerSize = 15 + bassAvg * 35 + state.beatIntensity * 30;
    const centerColor = hsvToRgb(scheme.center.h, scheme.center.s, 0.9);

    ctx.save();
    const gradient = ctx.createRadialGradient(centerX, centerY, 0, centerX, centerY, centerSize);
    gradient.addColorStop(0, `rgba(255, 255, 255, ${0.8 + bassAvg * 0.2})`);
    gradient.addColorStop(0.5, `rgba(${centerColor.r}, ${centerColor.g}, ${centerColor.b}, 0.9)`);
    gradient.addColorStop(1, `rgba(${centerColor.r}, ${centerColor.g}, ${centerColor.b}, 0.2)`);

    ctx.fillStyle = gradient;
    ctx.shadowColor = `rgb(${centerColor.r}, ${centerColor.g}, ${centerColor.b})`;
    ctx.shadowBlur = 20 + bassAvg * 30;
    ctx.beginPath();
    ctx.arc(centerX, centerY, centerSize, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    // Beat flash effect
    if (state.beatIntensity > 0.3) {
        ctx.save();
        ctx.globalAlpha = state.beatIntensity * 0.15;
        ctx.fillStyle = `rgb(${centerColor.r}, ${centerColor.g}, ${centerColor.b})`;
        ctx.fillRect(0, 0, width, height);
        ctx.restore();
    }
}


// ============================================================
// BEAT HANDLING
// ============================================================

function handleBeat(centerX, centerY, intensity) {
    const scheme = colorSchemes[config.colorScheme];
    const beatColor = hsvToRgb(scheme.center.h, scheme.center.s, 1.0);
    const isHardHit = intensity > 0.7;

    // Spawn particle explosion - more particles for hard hits
    if (config.effects.particles) {
        const particleCount = Math.floor(40 + intensity * 200);
        particleSystem.spawn(centerX, centerY, particleCount, {
            vMin: 2 + intensity * 2,
            vMax: 8 + intensity * 8,
            life: 40 + intensity * 30,
            size: 2 + intensity * 3,
            color: beatColor,
            type: 'default'
        });
    }

    // Create shockwave - larger and more visible for hard hits
    const rect = canvas.getBoundingClientRect();
    const maxRadius = Math.min(rect.width, rect.height) / 2;
    const shockwaveRadius = isHardHit ? maxRadius * 1.2 : maxRadius * 0.8;
    shockwaves.push(new Shockwave(centerX, centerY, shockwaveRadius, beatColor));

    // Extra shockwave for hard hits
    if (isHardHit) {
        setTimeout(() => {
            shockwaves.push(new Shockwave(centerX, centerY, shockwaveRadius * 0.7, beatColor));
        }, 100);
    }

    console.log(`[BEAT] Detected with intensity: ${intensity.toFixed(2)}${isHardHit ? ' (HARD HIT)' : ''}`);
}
