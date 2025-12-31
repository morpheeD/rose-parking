/**
 * Parking Management System - Frontend Application
 * Handles multiple parkings, real-time updates via WebSocket, and user interactions.
 */

// Socket.IO connection
const socket = io();

// DOM Elements
const elements = {
    // Parking selection
    parkingSelect: document.getElementById('parkingSelect'),
    cameraSelect: document.getElementById('cameraSelect'),

    // Stats
    occupiedCount: document.getElementById('occupiedCount'),
    availableCount: document.getElementById('availableCount'),
    maxCapacity: document.getElementById('maxCapacity'),
    occupancyPercent: document.getElementById('occupancyPercent'),
    occupancyFill: document.getElementById('occupancyFill'),
    occupancyStatus: document.getElementById('occupancyStatus'),
    totalEntries: document.getElementById('totalEntries'),
    totalExits: document.getElementById('totalExits'),

    // Meta
    lastUpdate: document.getElementById('lastUpdate'),
    connectionStatus: document.getElementById('connectionStatus'),
    dashboardTitle: document.querySelector('.header h1.title'),

    // Forms & Actions
    configForm: document.getElementById('configForm'),
    maxCapacityInput: document.getElementById('maxCapacityInput'),
    resetBtn: document.getElementById('resetBtn'),
    debugLink: document.getElementById('debugLink')
};

// State
const state = {
    parkings: [],
    selectedParkingId: null,
    selectedCameraId: null
};

/**
 * Initialize the application
 */
async function init() {
    setupEventListeners();
    await loadParkings();
}

/**
 * Setup all event listeners
 */
function setupEventListeners() {
    // Socket events
    socket.on('connect', handleConnect);
    socket.on('disconnect', handleDisconnect);
    socket.on('parking_update', handleParkingUpdate);

    // User interactions
    elements.parkingSelect.addEventListener('change', handleParkingSelectionChange);
    elements.cameraSelect.addEventListener('change', handleCameraSelectionChange);
    elements.configForm.addEventListener('submit', handleConfigSubmit);
    elements.resetBtn.addEventListener('click', handleReset);
}

/**
 * Fetch all parkings and populate the selector
 */
async function loadParkings() {
    try {
        const response = await fetch('/api/parkings');
        if (!response.ok) throw new Error('Failed to fetch parkings');

        state.parkings = await response.json();

        const select = elements.parkingSelect;
        select.innerHTML = ''; // Clear existing options

        if (state.parkings.length === 0) {
            select.innerHTML = '<option>Aucun parking trouvé</option>';
            // Hide dashboard elements
            document.querySelector('.dashboard').style.display = 'none';
            return;
        }

        state.parkings.forEach(parking => {
            const option = document.createElement('option');
            option.value = parking.id;
            option.textContent = parking.name;
            select.appendChild(option);
        });

        // Load data for the first parking by default
        state.selectedParkingId = state.parkings[0].id;
        await loadParkingData(state.selectedParkingId);

    } catch (error) {
        console.error('Error loading parkings:', error);
        elements.parkingSelect.innerHTML = '<option>Erreur de chargement</option>';
    }
}

/**
 * Load all data for a specific parking
 * @param {number} parkingId - The ID of the parking to load
 */
async function loadParkingData(parkingId) {
    state.selectedParkingId = parkingId;
    console.log(`Loading data for parking ID: ${parkingId}`);

    try {
        // Fetch stats, config, and cameras concurrently
        const [statsRes, configRes, camerasRes] = await Promise.all([
            fetch(`/api/parkings/${parkingId}/stats`),
            fetch(`/api/parkings/${parkingId}/config`),
            fetch(`/api/parkings/${parkingId}/cameras`)
        ]);

        if (!statsRes.ok || !configRes.ok || !camerasRes.ok) {
            throw new Error('Failed to load parking data');
        }

        const stats = await statsRes.json();
        const config = await configRes.json();
        const cameras = await camerasRes.json();

        // Update UI with the new data
        updateDashboardTitle();
        handleParkingUpdate(stats);
        elements.maxCapacityInput.value = config.max_capacity;
        populateCameraSelector(cameras);

    } catch (error) {
        console.error(`Error loading data for parking ${parkingId}:`, error);
    }
}

/**
 * Populate the camera selector for the current parking
 * @param {Array} cameras - List of camera objects
 */
function populateCameraSelector(cameras) {
    const select = elements.cameraSelect;
    select.innerHTML = ''; // Clear existing

    if (cameras.length === 0) {
        select.innerHTML = '<option>Aucune caméra</option>';
        state.selectedCameraId = null;
    } else {
        cameras.forEach(camera => {
            const option = document.createElement('option');
            option.value = camera.id;
            option.textContent = camera.name;
            select.appendChild(option);
        });
        state.selectedCameraId = cameras[0].id;
    }
    updateDebugLink();
}

/**
 * Update the href for the debug link based on selections
 */
function updateDebugLink() {
    if (state.selectedParkingId && state.selectedCameraId) {
        elements.debugLink.href = `/debug?parking_id=${state.selectedParkingId}&camera_id=${state.selectedCameraId}`;
        elements.debugLink.classList.remove('disabled');
    } else {
        elements.debugLink.href = '#';
        elements.debugLink.classList.add('disabled');
    }
}

/**
 * Handle a change in the selected parking
 */
function handleParkingSelectionChange(event) {
    const newParkingId = parseInt(event.target.value, 10);
    if (newParkingId !== state.selectedParkingId) {
        loadParkingData(newParkingId);
    }
}

/**
 * Handle a change in the selected camera
 */
function handleCameraSelectionChange(event) {
    state.selectedCameraId = parseInt(event.target.value, 10);
    updateDebugLink();
}


// --- WebSocket and UI Update Handlers ---

/**
 * Handle WebSocket connection event
 */
function handleConnect() {
    console.log('Connected to server via WebSocket');
    updateConnectionStatus(true);
    // Request an update for the current parking
    if (state.selectedParkingId) {
        socket.emit('request_update', { parking_id: state.selectedParkingId });
    }
}

/**
 * Handle WebSocket disconnection event
 */
function handleDisconnect() {
    console.warn('Disconnected from server');
    updateConnectionStatus(false);
}

/**
 * Handle a `parking_update` event from WebSocket
 * @param {object} data - The stats object from the server
 */
function handleParkingUpdate(data) {
    // Only update the UI if the event is for the currently selected parking
    if (data.parking_id !== state.selectedParkingId) {
        return;
    }

    console.log(`Received update for parking ${data.parking_id}:`, data);

    // Update stats with animation
    updateStatValue(elements.occupiedCount, data.occupied);
    updateStatValue(elements.availableCount, data.available);
    updateStatValue(elements.maxCapacity, data.max_capacity);
    updateStatValue(elements.occupancyPercent, data.occupancy_percent + '%');
    updateStatValue(elements.totalEntries, data.total_entries);
    updateStatValue(elements.totalExits, data.total_exits);
    updateOccupancyBar(data.occupancy_percent);
    updateStatusMessage(data.occupancy_percent, data.available);
    updateTimestamp(data.timestamp);
}


// --- Action Handlers (Forms, Buttons) ---

/**
 * Handle config form submission
 */
async function handleConfigSubmit(e) {
    e.preventDefault();
    const parkingId = state.selectedParkingId;
    if (!parkingId) return;

    const maxCapacity = parseInt(elements.maxCapacityInput.value);
    if (isNaN(maxCapacity) || maxCapacity < 1) {
        alert('La capacité doit être un nombre valide (au moins 1)');
        return;
    }

    try {
        const response = await fetch(`/api/parkings/${parkingId}/config`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ max_capacity: maxCapacity })
        });
        const data = await response.json();
        showNotification(data.success ? 'Configuration mise à jour' : 'Erreur de mise à jour', data.success ? 'success' : 'error');
    } catch (error) {
        console.error('Error updating config:', error);
        showNotification('Erreur de connexion', 'error');
    }
}

/**
 * Handle reset button click
 */
async function handleReset() {
    const parkingId = state.selectedParkingId;
    if (!parkingId) return;

    if (!confirm(`Êtes-vous sûr de vouloir réinitialiser le compteur pour le parking sélectionné ?`)) {
        return;
    }

    try {
        const response = await fetch(`/api/parkings/${parkingId}/reset`, { method: 'POST' });
        const data = await response.json();
        showNotification(data.success ? 'Compteur réinitialisé' : 'Erreur de réinitialisation', data.success ? 'success' : 'error');
    } catch (error) {
        console.error('Error resetting count:', error);
        showNotification('Erreur de connexion', 'error');
    }
}


// --- UI Helper Functions ---

function updateDashboardTitle() {
    const selectedParking = state.parkings.find(p => p.id === state.selectedParkingId);
    if (selectedParking) {
        elements.dashboardTitle.innerHTML = `<span class="icon">🚗</span> ${selectedParking.name}`;
    }
}

function updateConnectionStatus(connected) {
    const { statusDot, statusText } = {
        statusDot: elements.connectionStatus.querySelector('.status-dot'),
        statusText: elements.connectionStatus.querySelector('.status-text')
    };
    statusDot.classList.toggle('connected', connected);
    statusText.textContent = connected ? 'Connecté' : 'Déconnecté';
}

function updateStatValue(element, newValue) {
    if (element.textContent !== String(newValue)) {
        element.classList.add('updating');
        element.textContent = newValue;
        setTimeout(() => element.classList.remove('updating'), 500);
    }
}

function updateOccupancyBar(percent) {
    const fill = elements.occupancyFill;
    fill.style.width = percent + '%';
    fill.classList.remove('warning', 'danger');
    if (percent >= 90) fill.classList.add('danger');
    else if (percent >= 70) fill.classList.add('warning');
}

function updateStatusMessage(percent, available) {
    const { indicator, message } = {
        indicator: elements.occupancyStatus.querySelector('.status-indicator'),
        message: elements.occupancyStatus.querySelector('.status-message')
    };
    indicator.classList.remove('warning', 'danger');
    if (percent >= 90) {
        indicator.classList.add('danger');
        message.textContent = `Parking presque plein ! Seulement ${available} place(s) restante(s).`;
    } else if (percent >= 70) {
        indicator.classList.add('warning');
        message.textContent = `Occupation élevée - ${available} place(s) disponible(s).`;
    } else {
        message.textContent = `Occupation normale - ${available} place(s) disponible(s).`;
    }
}

function updateTimestamp(isoString) {
    const date = new Date(isoString);
    elements.lastUpdate.textContent = date.toLocaleString('fr-FR', { timeStyle: 'medium' });
}

function showNotification(message, type = 'info') {
    // A simple alert, can be replaced with a more sophisticated toast notification library
    alert(`[${type.toUpperCase()}] ${message}`);
}

// --- App Entry Point ---
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
} else {
    init();
}
