async function init() {
  await fetch('/api/init', { method: 'POST' });
  addMessage("👋 Hello! Kaise hain aap? Kya aap trip plan karna chahenge? Destination, dates, travelers, budget, preferences batayein. For example: 'Paris, 2025-12-10, 2 travelers, budget: 1000 USD'", "bot");
}
init();

const messagesEl = document.getElementById('messages');
const sendBtn = document.getElementById('sendBtn');
const userInput = document.getElementById('userInput');

// ================== HELPERS ==================
function addMessage(text, who = 'bot') {
  if (!text) return;
  const d = document.createElement('div');
  d.className = 'message ' + (who === 'user' ? 'user' : 'bot');
  d.innerHTML = `<div class="bubble">${text.replace(/\n/g, '<br>')}</div>`;
  messagesEl.appendChild(d);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function showTyping() {
  const d = document.createElement('div');
  d.className = 'message bot typing';
  d.innerHTML = '<div class="bubble"><span class="dot"></span><span class="dot"></span><span class="dot"></span></div>';
  messagesEl.appendChild(d);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return d;
}

function generatePDF(itinerary) {
  const { jsPDF } = window.jspdf;
  const doc = new jsPDF();
  let content = `Destination: ${itinerary.destination || '—'}
Current Step: ${itinerary.step || '—'}
Flights: ${itinerary.flights ? JSON.stringify(itinerary.flights).substring(0, 200) + '...' : 'No flights found'}
Packing List: ${itinerary.packing ? itinerary.packing.join(', ') : 'No packing list'}
Visa Info: ${itinerary.visa ? itinerary.visa.requirement : 'No visa info available'}
Money Exchange: ${itinerary.fx ? '1 USD ≈ ' + itinerary.fx + ' PKR' : 'No exchange rates found'}`;
  doc.text(content, 10, 10);
  doc.save('trip_itinerary.pdf');
}

async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) {
    const t = await res.text();
    throw new Error(`HTTP ${res.status}: ${t}`);
  }
  return await res.json();
}

// ================== API HELPERS ==================
const api = {
  visa: (p, d) => fetchJSON(`/api/visa?passport=${encodeURIComponent(p)}&destination=${encodeURIComponent(d)}`),
  luggage: (lat, lon) => fetchJSON(`/api/luggage?lat=${lat}&lon=${lon}`),
  flights: (o, d, date, adults = '1') => fetchJSON(`/api/flights?origin=${o}&destination=${d}&departure_date=${date}&adults=${adults}`),
  places: (q) => fetchJSON(`/api/places?q=${encodeURIComponent(q)}`),
  exchange: (base, target, amount) => fetchJSON(`/api/exchange?base=${base}&target=${target}&amount=${amount}`),
  booking: (place) => fetchJSON(`/api/booking_link?place=${encodeURIComponent(place)}`),
  geo: (q) => fetchJSON(`/api/geo?q=${encodeURIComponent(q)}`),
  iata: (q) => fetchJSON(`/api/iata?q=${encodeURIComponent(q)}`),
  weather: (lat, lon) => fetchJSON(`/api/weather?lat=${lat}&lon=${lon}`),
  taxi: (origin) => fetchJSON(`/api/taxi?origin=${encodeURIComponent(origin)}`)
};

// ================== SEND ==================
async function sendMessage() {
  const v = userInput.value.trim();
  if (!v) return;

  addMessage(v, 'user');
  userInput.value = '';

  const typing = showTyping();

  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: v })
    });

    const j = await res.json();
    typing.remove();

    if (j.error) {
      addMessage('❌ Error: ' + j.error);
      return;
    }

    if (j.reply) addMessage(j.reply, 'bot');
    if (j.trip_data) renderItinerary(j.trip_data);

  } catch (e) {
    typing.remove();
    addMessage('❌ Error: ' + e.message);
  }
}

sendBtn.onclick = sendMessage;
userInput.addEventListener('keypress', e => {
  if (e.key === 'Enter') sendMessage();
});

// ================== MAP ==================
let map, markers = [];
function ensureMap(lat, lng) {
  const el = document.getElementById('map');
  if (!window.L) return;
  if (!map) {
    map = L.map(el).setView([lat, lng], 12);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19 }).addTo(map);
  }
  addMarker(lat, lng, "Destination");
}

function addMarker(lat, lng, label) {
  const marker = L.marker([lat, lng]).addTo(map);
  marker.bindPopup(`<b>${label}</b>`);
  markers.push(marker);
}

// ================== RENDER ==================
async function renderItinerary(obj) {
  document.querySelector('.itinerary-panel h4').innerHTML =
    `<i class="fa-solid fa-suitcase-rolling"></i> ${obj.destination || 'Trip Itinerary'}`;

  const area = document.getElementById('cardArea');
  area.innerHTML = '';

  if (obj.geo) ensureMap(obj.geo.lat, obj.geo.lng);

  // --- Overview ---
  const summary = document.createElement('div');
  summary.className = 'trip-card';
  summary.innerHTML = `<h6><i class="fa-solid fa-map-location-dot"></i> Overview</h6>
<p><b>Destination:</b> ${obj.destination || '—'}</p>
<p><b>Current Step:</b> ${obj.step || '—'}</p>`;
  area.appendChild(summary);

  // --- Flights ---
  if (obj.flights) {
    const card = document.createElement('div');
    card.className = 'trip-card';
    card.innerHTML = `<h6><i class="fa-solid fa-plane"></i> Flight Options</h6>`;
    if (obj.flights.data && obj.flights.data.length) {
      obj.flights.data.slice(0, 3).forEach(f => {
        const seg = f.itineraries[0].segments[0];
        card.innerHTML += `<div class="flight">
          <div><b>${seg.carrierCode}</b> ${seg.departure.iataCode} → ${seg.arrival.iataCode}</div>
          <div>${seg.departure.at} → ${seg.arrival.at}</div>
          <div><b>$${f.price.total}</b></div>
        </div>`;
      });
    } else {
      card.innerHTML += `<p>No flights found.</p>`;
    }
    area.appendChild(card);
  }

  // --- Packing ---
  if (obj.packing) {
    const card = document.createElement('div');
    card.className = 'trip-card';
    card.innerHTML = `<h6><i class="fa-solid fa-suitcase"></i> Packing List</h6> 
      ${obj.packing.map(i => `<span class="badge bg-secondary">${i}</span>`).join(' ')}`;
    area.appendChild(card);
  }

  // --- Visa ---
  if (obj.visa) {
    const card = document.createElement('div');
    card.className = 'trip-card';
    card.innerHTML = `<h6><i class="fa-solid fa-passport"></i> Visa Info</h6>
<p>${obj.visa.requirement || JSON.stringify(obj.visa)}</p>`;
    area.appendChild(card);
  }

  // --- FX ---
  if (obj.fx) {
    const card = document.createElement('div');
    card.className = 'trip-card';
    card.innerHTML = `<h6><i class="fa-solid fa-coins"></i> Money Exchange</h6>
<p>💵 1 USD ≈ <b>${obj.fx} PKR</b></p>`;
    area.appendChild(card);
  }

  // --- Hotels ---
  if (obj.booking_link) {
    const card = document.createElement('div');
    card.className = 'trip-card';
    card.innerHTML = `<h6><i class="fa-solid fa-hotel"></i> Hotels</h6>
<a class="btn btn-sm btn-primary" target="_blank" rel="noopener" href="${obj.booking_link}">View on Booking.com</a>`;
    area.appendChild(card);
  }

  // --- Taxi Info ---
  if (obj.taxi) {
    const card = document.createElement('div');
    card.className = 'trip-card';
    card.innerHTML = `<h6><i class="fa-solid fa-taxi"></i> Taxi to Airport</h6>
<p>${obj.taxi}</p>`;
    area.appendChild(card);
  }

  // --- Download PDF ---
  const downloadButton = document.createElement('button');
  downloadButton.innerHTML = 'Download PDF';
  downloadButton.classList.add('btn', 'btn-primary');
  downloadButton.onclick = () => generatePDF(obj);
  area.appendChild(downloadButton);
}
