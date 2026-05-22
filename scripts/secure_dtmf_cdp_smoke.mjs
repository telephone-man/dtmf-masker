#!/usr/bin/env node
import crypto from "node:crypto";
import net from "node:net";

const DEBUG_PORT = Number(process.env.CHROME_DEBUG_PORT || 9222);
const LAB_URL = process.env.SECURE_DTMF_LAB_URL || "http://127.0.0.1:8011/secure-dtmf-lab";
const CALL_TIMEOUT_MS = Number(process.env.SECURE_DTMF_CALL_TIMEOUT_MS || 45000);

class CdpSocket {
  constructor(wsUrl) {
    this.wsUrl = new URL(wsUrl.replace("ws://[::1]", `ws://127.0.0.1`));
    this.nextId = 1;
    this.pending = new Map();
    this.events = [];
    this.buffer = Buffer.alloc(0);
    this.handshakeDone = false;
  }

  connect() {
    return new Promise((resolve, reject) => {
      const key = crypto.randomBytes(16).toString("base64");
      this.socket = net.connect(Number(this.wsUrl.port), this.wsUrl.hostname, () => {
        this.socket.write(
          [
            `GET ${this.wsUrl.pathname}${this.wsUrl.search} HTTP/1.1`,
            `Host: ${this.wsUrl.host}`,
            "Upgrade: websocket",
            "Connection: Upgrade",
            `Sec-WebSocket-Key: ${key}`,
            "Sec-WebSocket-Version: 13",
            "\r\n",
          ].join("\r\n"),
        );
      });
      this.socket.on("data", (chunk) => {
        this.buffer = Buffer.concat([this.buffer, chunk]);
        if (!this.handshakeDone) {
          const end = this.buffer.indexOf("\r\n\r\n");
          if (end === -1) {
            return;
          }
          const header = this.buffer.subarray(0, end).toString("utf8");
          if (!header.includes("101")) {
            reject(new Error(`WebSocket upgrade failed: ${header}`));
            return;
          }
          this.handshakeDone = true;
          this.buffer = this.buffer.subarray(end + 4);
          resolve();
        }
        this._readFrames();
      });
      this.socket.on("error", reject);
    });
  }

  send(method, params = {}) {
    const id = this.nextId++;
    const payload = JSON.stringify({ id, method, params });
    this._writeText(payload);
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      setTimeout(() => {
        if (this.pending.delete(id)) {
          reject(new Error(`CDP command timed out: ${method}`));
        }
      }, 30000);
    });
  }

  close() {
    if (this.socket) {
      this.socket.end();
    }
  }

  _writeText(text) {
    const payload = Buffer.from(text);
    const mask = crypto.randomBytes(4);
    let header;
    if (payload.length < 126) {
      header = Buffer.from([0x81, 0x80 | payload.length]);
    } else if (payload.length < 65536) {
      header = Buffer.alloc(4);
      header[0] = 0x81;
      header[1] = 0x80 | 126;
      header.writeUInt16BE(payload.length, 2);
    } else {
      header = Buffer.alloc(10);
      header[0] = 0x81;
      header[1] = 0x80 | 127;
      header.writeBigUInt64BE(BigInt(payload.length), 2);
    }
    const masked = Buffer.alloc(payload.length);
    for (let index = 0; index < payload.length; index += 1) {
      masked[index] = payload[index] ^ mask[index % 4];
    }
    this.socket.write(Buffer.concat([header, mask, masked]));
  }

  _readFrames() {
    while (this.buffer.length >= 2) {
      const first = this.buffer[0];
      const opcode = first & 0x0f;
      const masked = Boolean(this.buffer[1] & 0x80);
      let length = this.buffer[1] & 0x7f;
      let offset = 2;
      if (length === 126) {
        if (this.buffer.length < offset + 2) return;
        length = this.buffer.readUInt16BE(offset);
        offset += 2;
      } else if (length === 127) {
        if (this.buffer.length < offset + 8) return;
        length = Number(this.buffer.readBigUInt64BE(offset));
        offset += 8;
      }
      const maskOffset = masked ? 4 : 0;
      if (this.buffer.length < offset + maskOffset + length) return;
      let payload = this.buffer.subarray(offset + maskOffset, offset + maskOffset + length);
      if (masked) {
        const mask = this.buffer.subarray(offset, offset + 4);
        payload = Buffer.from(payload.map((byte, index) => byte ^ mask[index % 4]));
      }
      this.buffer = this.buffer.subarray(offset + maskOffset + length);
      if (opcode === 0x1) {
        this._handleMessage(payload.toString("utf8"));
      } else if (opcode === 0x8) {
        this.close();
      } else if (opcode === 0x9) {
        this.socket.write(Buffer.from([0x8a, 0x00]));
      }
    }
  }

  _handleMessage(text) {
    const message = JSON.parse(text);
    if (message.id) {
      const pending = this.pending.get(message.id);
      if (!pending) return;
      this.pending.delete(message.id);
      if (message.error) {
        pending.reject(new Error(JSON.stringify(message.error)));
      } else {
        pending.resolve(message.result);
      }
      return;
    }
    this.events.push(message);
  }
}

async function getJson(path) {
  const response = await fetch(`http://127.0.0.1:${DEBUG_PORT}${path}`);
  if (!response.ok) {
    throw new Error(`${path} returned ${response.status}`);
  }
  return response.json();
}

async function waitFor(description, fn, timeoutMs = 10000) {
  const start = Date.now();
  let last;
  while (Date.now() - start < timeoutMs) {
    try {
      const result = await fn();
      if (result) return result;
    } catch (error) {
      last = error;
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`${description} timed out${last ? `: ${last.message}` : ""}`);
}

async function evaluate(cdp, expression, { timeoutMs = 10000 } = {}) {
  const result = await cdp.send("Runtime.evaluate", {
    expression,
    awaitPromise: true,
    returnByValue: true,
    timeout: timeoutMs,
  });
  if (result.exceptionDetails) {
    throw new Error(result.exceptionDetails.text || "Runtime.evaluate failed");
  }
  return result.result.value;
}

function jsWait(predicate, timeoutMs = 10000) {
  return `new Promise((resolve, reject) => {
    const start = Date.now();
    const tick = () => {
      try {
        const result = (${predicate})();
        if (result) return resolve(result);
      } catch (error) {}
      if (Date.now() - start > ${timeoutMs}) return reject(new Error("wait timed out"));
      setTimeout(tick, 250);
    };
    tick();
  })`;
}

function jsWaitExpression(expression, timeoutMs = 10000) {
  return `new Promise((resolve, reject) => {
    const start = Date.now();
    const tick = () => {
      try {
        const result = (${expression});
        if (result) return resolve(result);
      } catch (error) {}
      if (Date.now() - start > ${timeoutMs}) return reject(new Error("wait timed out"));
      setTimeout(tick, 250);
    };
    tick();
  })`;
}

async function main() {
  const pages = await getJson("/json/list");
  const page = pages.find((item) => item.url === LAB_URL) || pages.find((item) => item.type === "page");
  if (!page) throw new Error("No Chrome page target found");

  const cdp = new CdpSocket(page.webSocketDebuggerUrl);
  await cdp.connect();
  await cdp.send("Runtime.enable");
  await cdp.send("Page.enable");
  await cdp.send("Log.enable");
  await cdp.send("Console.enable");
  await cdp.send("Page.navigate", { url: LAB_URL });

  const readState = () =>
    evaluate(cdp, `({
      callerRegister: document.querySelector("#callerRegisterState")?.textContent,
      receiverRegister: document.querySelector("#receiverRegisterState")?.textContent,
      callerCall: document.querySelector("#callerCallState")?.textContent,
      receiverCall: document.querySelector("#receiverCallState")?.textContent,
      captureState: document.querySelector("#captureState")?.textContent,
      digitCount: document.querySelector("#digitCount")?.textContent,
      maskedValue: document.querySelector("#maskedValue")?.textContent,
      debugStream: document.querySelector("#debugDigitStream")?.textContent,
      transactionState: document.querySelector("#transactionState")?.textContent,
      evidence: window.__secureDtmfLabEvidence,
      log: document.querySelector("#log")?.textContent
    })`).catch((error) => ({ snapshotError: error.message }));

  try {
  await evaluate(cdp, jsWait(() => document.querySelector("#registerButton") && !document.querySelector("#registerButton").disabled, 15000));
  const initial = await evaluate(cdp, `({
    title: document.querySelector("h1")?.textContent,
    callerPanel: document.querySelector("#callerExtensionLabel")?.textContent,
    receiverPanel: document.querySelector("#receiverExtensionLabel")?.textContent,
    remoteMuted: Array.from(document.querySelectorAll("audio")).every((audio) => audio.muted),
    wsPort: /15166/.test(document.documentElement.innerText) || /15166/.test(document.documentElement.innerHTML)
  })`);

  await evaluate(cdp, `document.querySelector("#registerButton").click(); true`);
  await evaluate(cdp, jsWait(() => (
    document.querySelector("#callerRegisterState")?.textContent === "Registered" &&
    document.querySelector("#receiverRegisterState")?.textContent === "Registered"
  ), 30000));

  await evaluate(cdp, `document.querySelector("#callButton").click(); true`);
  await evaluate(cdp, jsWait(() => (
    document.querySelector("#callerCallState")?.textContent === "Established" &&
    document.querySelector("#receiverCallState")?.textContent === "Established"
  ), CALL_TIMEOUT_MS));

  await evaluate(cdp, `document.querySelector("#startCaptureButton").click(); true`);
  await evaluate(cdp, jsWait(() => (
    document.querySelector("#captureState")?.textContent === "capture_started" &&
    !document.querySelector('[data-tone="1"]')?.disabled
  ), 15000));

  let expectedDigits = await evaluate(cdp, `Number(document.querySelector("#digitCount")?.textContent || "0")`);
  for (const tone of ["1", "2", "3", "4"]) {
    await evaluate(cdp, `document.querySelector('[data-tone="${tone}"]').click(); true`);
    expectedDigits += 1;
    await evaluate(
      cdp,
      jsWaitExpression(`Number(document.querySelector("#digitCount")?.textContent || "0") >= ${expectedDigits}`, 12000),
    );
  }

  await evaluate(cdp, `document.querySelector("#showDemoDigitsToggle").click(); true`);
  for (const tone of ["5", "6"]) {
    await evaluate(cdp, `document.querySelector('[data-tone="${tone}"]').click(); true`);
    expectedDigits += 1;
    await evaluate(
      cdp,
      jsWaitExpression(`Number(document.querySelector("#digitCount")?.textContent || "0") >= ${expectedDigits}`, 12000),
    );
  }
  await evaluate(cdp, jsWait(() => /56/.test(document.querySelector("#debugDigitStream")?.textContent || ""), 20000));

  await evaluate(cdp, `document.querySelector("#finishCaptureButton").click(); true`);
  await evaluate(cdp, jsWait(() => /TEST_PAYMENT_CAPTURE_COMPLETE/.test(document.querySelector("#transactionState")?.textContent || ""), 15000));

  const beforeReset = await evaluate(cdp, `({
    callerRegister: document.querySelector("#callerRegisterState")?.textContent,
    receiverRegister: document.querySelector("#receiverRegisterState")?.textContent,
    callerCall: document.querySelector("#callerCallState")?.textContent,
    receiverCall: document.querySelector("#receiverCallState")?.textContent,
    captureState: document.querySelector("#captureState")?.textContent,
    digitCount: document.querySelector("#digitCount")?.textContent,
    maskedValue: document.querySelector("#maskedValue")?.textContent,
    debugStream: document.querySelector("#debugDigitStream")?.textContent,
    transactionState: document.querySelector("#transactionState")?.textContent,
    evidence: window.__secureDtmfLabEvidence,
    log: document.querySelector("#log")?.textContent
  })`);

  await evaluate(cdp, `document.querySelector("#resetButton").click(); true`);
  await evaluate(cdp, jsWait(() => document.querySelector("#captureState")?.textContent === "Idle", 10000));
  const afterReset = await evaluate(cdp, `({
    captureState: document.querySelector("#captureState")?.textContent,
    digitCount: document.querySelector("#digitCount")?.textContent,
    maskedValue: document.querySelector("#maskedValue")?.textContent,
    transactionState: document.querySelector("#transactionState")?.textContent,
    evidence: window.__secureDtmfLabEvidence,
    log: document.querySelector("#log")?.textContent
  })`);

  const consoleEvents = cdp.events
    .filter((event) => ["Runtime.consoleAPICalled", "Log.entryAdded"].includes(event.method))
    .map((event) => event.params);

  console.log(JSON.stringify({ initial, beforeReset, afterReset, consoleEvents }, null, 2));
  } catch (error) {
    const failure = await readState();
    const consoleEvents = cdp.events
      .filter((event) => ["Runtime.consoleAPICalled", "Log.entryAdded"].includes(event.method))
      .map((event) => event.params);
    console.log(JSON.stringify({ error: error.message, failure, consoleEvents }, null, 2));
    throw error;
  } finally {
  cdp.close();
  }
}

main().catch((error) => {
  console.error(error.stack || error.message || error);
  process.exit(1);
});
