"use strict";

// Same-origin relative URLs work with the mock server and the real ESP32.
const STATUS_INTERVAL = 750;
const CLIENT_INTERVAL = 3000;
const REQUEST_TIMEOUT = 1800;
const el = id => document.getElementById(id);
let statusBusy = false, clientBusy = false, commandBusy = false;
let connected = false, forbidden = false, measurement = null;

async function request(path, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT);
    try {
        const response = await fetch(path, {
            ...options, cache: "no-store", signal: controller.signal
        });
        if (!response.ok) {
            const error = new Error("HTTP " + response.status);
            error.status = response.status;
            throw error;
        }
        return await response.json();
    } finally {
        clearTimeout(timer);
    }
}

function updateButtons() {
    el("powerOn").disabled = el("powerOff").disabled =
        !connected || commandBusy || forbidden;
    el("measure").disabled = !connected || !!measurement || forbidden;
}

function connectionState(online, message = "") {
    connected = online;
    const badge = el("connection");
    badge.textContent = online ? "Connected" : "Disconnected";
    badge.className = "connection " + (online ? "online" : "offline");
    el("message").textContent = message;
    el("message").hidden = !message;
    updateButtons();
}

function handleError(error) {
    if (error.status === 403) {
        forbidden = true;
        connectionState(false, "Access denied. Reload the page to view the registration information.");
        // The server returns the actual client-specific 403 page at /.
        location.replace("/");
        return;
    }
    connectionState(false, "Connection/request failed. Retrying automatically. Displayed values may be outdated.");
}

function renderStatus(data) {
    if (!["on", "off"].includes(data.led) ||
        !Number.isInteger(data.touches) || data.touches < 0) {
        throw new Error("Invalid status response");
    }
    el("ledState").textContent = data.led.toUpperCase();
    el("ledLight").classList.toggle("on", data.led === "on");
    el("touchCount").textContent = data.touches;
}

function recordLatency(ms) {
    if (!measurement) return;
    measurement.push(ms);
    if (measurement.length === 10) {
        const average = measurement.reduce((a, b) => a + b, 0) / measurement.length;
        el("latencyResult").textContent =
            "Average: " + average.toFixed(2) + " ms | Samples (ms): " +
            measurement.map(x => x.toFixed(2)).join(", ");
        measurement = null;
        updateButtons();
    } else {
        el("latencyResult").textContent = "Measuring… " + measurement.length + "/10";
    }
}

async function getStatus() {
    // Skip overlapping status requests and avoid stale updates during a command.
    if (statusBusy || commandBusy || forbidden) return;
    statusBusy = true;
    const activeMeasurement = measurement;
    const start = performance.now();
    try {
        const data = await request("/api/status");
        const elapsed = performance.now() - start;
        if (!forbidden) {
            renderStatus(data);
            connectionState(true);
            if (activeMeasurement && activeMeasurement === measurement) recordLatency(elapsed);
        }
    } catch (error) {
        handleError(error);
        if (measurement) {
            measurement = null;
            el("latencyResult").textContent = "Test interrupted. Reconnect and start again.";
            updateButtons();
        }
    } finally {
        statusBusy = false;
    }
}

async function setLED(state) {
    if (!connected || commandBusy || forbidden) return;
    commandBusy = true;
    updateButtons();
    try {
        // Wait for a current status request to finish before sending the change.
        while (statusBusy) await new Promise(resolve => setTimeout(resolve, 20));
        if (forbidden) return;
        const data = await request("/api/led", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({state})
        });
        if (!["on", "off"].includes(data.led)) throw new Error("Invalid LED response");
        el("ledState").textContent = data.led.toUpperCase();
        el("ledLight").classList.toggle("on", data.led === "on");
        connectionState(true);
    } catch (error) {
        handleError(error);
    } finally {
        commandBusy = false;
        updateButtons();
        getStatus();
    }
}

async function getClients() {
    if (clientBusy || forbidden) return;
    clientBusy = true;
    try {
        const clients = await request("/api/clients");
        if (!Array.isArray(clients) || !clients.every(client =>
            client && typeof client.mac === "string" &&
            typeof client.ip === "string" && typeof client.allowed === "boolean")) {
            throw new Error("Invalid clients response");
        }
        const rows = el("clientRows");
        rows.replaceChildren();
        el("deviceCount").textContent = clients.length + " device(s)";
        el("clientsMessage").textContent = "";
        if (!clients.length) {
            const cell = rows.insertRow().insertCell();
            cell.colSpan = 3;
            cell.textContent = "No connected devices";
        }
        for (const client of clients) {
            const row = rows.insertRow();
            row.insertCell().textContent = client.mac; // textContent prevents HTML injection
            row.insertCell().textContent = client.ip;
            const badge = document.createElement("span");
            badge.className = "access " + (client.allowed ? "allowed" : "denied");
            badge.textContent = client.allowed ? "Allowed" : "Denied";
            row.insertCell().appendChild(badge);
        }
    } catch (error) {
        if (error.status === 403) handleError(error);
        el("clientsMessage").textContent = "Device list unavailable; retrying…";
    } finally {
        clientBusy = false;
    }
}

el("powerOn").addEventListener("click", () => setLED("on"));
el("powerOff").addEventListener("click", () => setLED("off"));
el("measure").addEventListener("click", () => {
    if (measurement || !connected) return;
    measurement = [];
    el("latencyResult").textContent = "Measuring… 0/10";
    updateButtons();
});

getStatus();
getClients();
setInterval(getStatus, STATUS_INTERVAL);
setInterval(getClients, CLIENT_INTERVAL);
