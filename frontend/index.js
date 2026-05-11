// ========================
// ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ
// ========================

// Устанавливаем минимальную дату - сегодня
const dateInput = document.getElementById('date');
const today = new Date().toISOString().split('T')[0];
dateInput.min = today;

// Получаем элементы DOM
const connector_types = document.getElementById("connector_type");
const stationsContainer = document.getElementById("station_id");
const stationName = document.getElementById("station_name");
const stationAddress = document.getElementById("station_address");
const stationConnector = document.getElementById("station_connector");
const stationPower = document.getElementById("station_power");
const stationPrice = document.getElementById("station_price");
const stationStatus = document.getElementById("station_status");

// Кнопки
const searchBtn = document.querySelector('.search-btn');
const bookBtn = document.querySelector('.book-btn');
const form = document.getElementById('search_form');

// Глобальная переменная для хранения данных
let currentUser = {
    id: 1  // Временно, позже будет браться из авторизации
};

let lastSearchData = {
    availableConnectors: [],     // Все найденные разъемы
    selectedConnectorId: null,   // ID выбранного разъема
    selectedStationId: null,     // ID выбранной станции
    date: null,
    start_time: null,
    end_time: null,
    connector_type: null
};

// ========================
// 1. ЗАГРУЗКА ТИПОВ РАЗЪЕМОВ
// ========================

async function getConnectorTypes() {
    try {
        const response = await fetch("http://localhost:8000/connector_types");
        const data = await response.json();
        return data;
    } catch (error) {
        console.error("Ошибка загрузки типов разъемов:", error);
        return [];
    }
}

getConnectorTypes().then(data => {
    // Добавляем опцию "Любой тип"
    let anyOption = document.createElement("option");
    anyOption.value = "";
    anyOption.textContent = "Любой тип";
    connector_types.appendChild(anyOption);
    
    data.forEach(connector_type => {
        let option = document.createElement("option");
        option.value = connector_type.name;
        option.textContent = connector_type.name;
        connector_types.appendChild(option);
    });
});

// ========================
// 2. ЗАГРУЗКА ВСЕХ СТАНЦИЙ
// ========================

async function getStations() {
    try {
        const response = await fetch("http://localhost:8000/stations");
        const data = await response.json();
        return data;
    } catch (error) {
        console.error("Ошибка загрузки станций:", error);
        return [];
    }
}

getStations().then(data => {
    stationsContainer.innerHTML = '<option value="">Выберите станцию</option>';
    
    data.forEach(station => {
        let option = document.createElement("option");
        option.value = station.id;
        option.textContent = station.name;
        option.dataset.address = station.address;
        option.dataset.status = station.status;
        stationsContainer.appendChild(option);
    });
});

// ========================
// 3. ПОИСК ДОСТУПНЫХ РАЗЪЕМОВ
// ========================

form.addEventListener('submit', async (event) => {
    event.preventDefault();
    
    const app = new FormData(form);
    const date = app.get("date");
    const start_time = app.get("start_time");
    const end_time = app.get("end_time");
    const connector_type = app.get("connector_type");
    
    // Валидация
    if (!date || !start_time || !end_time) {
        alert("Пожалуйста, заполните дату и время");
        return;
    }
    
    // Проверка, что время не прошедшее
    const start_datetime = new Date(`${date}T${start_time}`);
    const end_datetime = new Date(`${date}T${end_time}`);
    const now = new Date();
    
    if (start_datetime <= now) {
        alert("Нельзя выбрать прошедшее время");
        return;
    }
    
    if (end_datetime <= start_datetime) {
        alert("Время окончания должно быть позже времени начала");
        return;
    }
    
    // Формируем URL
    let url = `http://localhost:8000/available-connectors?start_time=${date}T${start_time}:00&end_time=${date}T${end_time}:00`;
    if (connector_type && connector_type !== "") {
        url += `&connector_type=${encodeURIComponent(connector_type)}`;
    }
    
    console.log("🔍 Поиск:", url);
    
    try {
        const response = await fetch(url, { method: 'GET' });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || "Ошибка поиска");
        }
        
        const connectors = await response.json();
        console.log("✅ Найдено разъемов:", connectors.length);
        
        // Сохраняем данные поиска
        lastSearchData = {
            availableConnectors: connectors,
            selectedConnectorId: null,
            selectedStationId: null,
            date: date,
            start_time: start_time,
            end_time: end_time,
            connector_type: connector_type || null
        };
        
        if (connectors.length > 0) {
            // Обновляем выпадающий список станций на основе найденных
            updateStationSelect(connectors);
            
            // Отображаем информацию о первой станции
            updateStationInfo(connectors[0].station_name);
            
            alert(`✅ Найдено ${connectors.length} доступных разъемов`);
        } else {
            stationsContainer.innerHTML = '<option value="">Нет доступных станций</option>';
            clearStationInfo();
            alert("❌ На выбранное время нет свободных разъемов");
        }
        
    } catch (error) {
        console.error("❌ Ошибка:", error);
        alert(`Ошибка: ${error.message}`);
    }
});

// ========================
// 4. ОБНОВЛЕНИЕ СПИСКА СТАНЦИЙ
// ========================

function updateStationSelect(connectors) {
    // Группируем разъемы по станциям
    const stationsMap = new Map();
    
    connectors.forEach(connector => {
        if (!stationsMap.has(connector.station_name)) {
            stationsMap.set(connector.station_name, {
                station_name: connector.station_name,
                address: connector.address,
                connectors: []
            });
        }
        stationsMap.get(connector.station_name).connectors.push(connector);
    });
    
    // Очищаем и заполняем select
    stationsContainer.innerHTML = '<option value="">Выберите станцию</option>';
    
    for (const [name, station] of stationsMap) {
        const option = document.createElement("option");
        option.value = name;
        option.textContent = `${name} (${station.connectors.length} разъемов)`;
        option.dataset.address = station.address;
        option.dataset.connectors = JSON.stringify(station.connectors);
        stationsContainer.appendChild(option);
    }
    
    // Добавляем обработчик выбора станции
    stationsContainer.onchange = () => {
        const selectedOption = stationsContainer.options[stationsContainer.selectedIndex];
        if (selectedOption.value) {
            updateStationInfo(selectedOption.value);
        } else {
            clearStationInfo();
        }
    };
}

// ========================
// 5. ОТОБРАЖЕНИЕ ИНФОРМАЦИИ О СТАНЦИИ
// ========================

function updateStationInfo(stationName) {
    // Находим все разъемы выбранной станции
    const stationConnectors = lastSearchData.availableConnectors.filter(
        c => c.station_name === stationName
    );
    
    if (stationConnectors.length === 0) {
        clearStationInfo();
        return;
    }
    
    const firstConnector = stationConnectors[0];
    
    // Обновляем отображение
    stationName.textContent = firstConnector.station_name || '—';
    stationAddress.textContent = firstConnector.address || '—';
    
    // Показываем все доступные типы разъемов
    const connectorTypes = stationConnectors.map(c => c.connector_type).join(', ');
    stationConnector.textContent = connectorTypes || '—';
    
    // Мощность (если есть)
    const maxPower = Math.max(...stationConnectors.map(c => c.max_power_kw || 0));
    stationPower.textContent = maxPower ? `${maxPower} кВт` : '—';
    
    // Цена (диапазон)
    const prices = stationConnectors.map(c => c.price_per_kwh);
    const minPrice = Math.min(...prices);
    const maxPrice = Math.max(...prices);
    
    if (stationPrice) {
        if (minPrice === maxPrice) {
            stationPrice.textContent = `${minPrice} ₽/кВт·ч`;
        } else {
            stationPrice.textContent = `${minPrice} - ${maxPrice} ₽/кВт·ч`;
        }
    }
    
    if (stationStatus) {
        stationStatus.textContent = "Работает";
    }
    
    // Сохраняем ID первой станции
    lastSearchData.selectedStationId = firstConnector.station_id;
}

function clearStationInfo() {
    stationName.textContent = '—';
    stationAddress.textContent = '—';
    stationConnector.textContent = '—';
    stationPower.textContent = '—';
    if (stationPrice) stationPrice.textContent = '—';
    if (stationStatus) stationStatus.textContent = '—';
}

// ========================
// 6. БРОНИРОВАНИЕ (ОСНОВНАЯ ФУНКЦИЯ)
// ========================

bookBtn.addEventListener('click', async () => {
    // Проверяем, есть ли выбранная станция
    const selectedStationName = stationsContainer.value;
    
    if (!selectedStationName) {
        alert("❌ Пожалуйста, сначала найдите доступные станции и выберите станцию");
        return;
    }
    
    // Проверяем, есть ли данные поиска
    if (!lastSearchData.availableConnectors.length) {
        alert("❌ Пожалуйста, сначала выполните поиск доступных станций");
        return;
    }
    
    // Находим разъемы выбранной станции
    const stationConnectors = lastSearchData.availableConnectors.filter(
        c => c.station_name === selectedStationName
    );
    
    if (stationConnectors.length === 0) {
        alert("❌ Для выбранной станции нет доступных разъемов");
        return;
    }
    
    // Если несколько разъемов, спрашиваем какой выбрать
    let selectedConnector = null;
    
    if (stationConnectors.length === 1) {
        selectedConnector = stationConnectors[0];
    } else {
        // Создаем выбор разъема
        const connectorOptions = stationConnectors.map((c, idx) => 
            `${idx + 1}. Разъем #${c.connector_number} (${c.connector_type}) - ${c.price_per_kwh} ₽/кВт·ч`
        ).join('\n');
        
        const choice = prompt(`На станции доступно ${stationConnectors.length} разъемов:\n${connectorOptions}\n\nВведите номер разъема (1-${stationConnectors.length}):`);
        
        if (!choice) {
            return; // Пользователь отменил
        }
        
        const index = parseInt(choice) - 1;
        if (isNaN(index) || index < 0 || index >= stationConnectors.length) {
            alert("❌ Неверный номер разъема");
            return;
        }
        
        selectedConnector = stationConnectors[index];
    }
    
    // Формируем данные для бронирования
    const start_datetime = `${lastSearchData.date}T${lastSearchData.start_time}:00`;
    const end_datetime = `${lastSearchData.date}T${lastSearchData.end_time}:00`;
    
    const bookingData = {
        user_id: currentUser.id,
        station_connector_id: selectedConnector.id,
        start_time: start_datetime,
        end_time: end_datetime
    };
    
    console.log("📝 Отправка бронирования:", bookingData);
    
    try {
        const response = await fetch("http://localhost:8000/bookings", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(bookingData)
        });
        
        const result = await response.json();
        
        if (!response.ok) {
            throw new Error(result.detail || "Ошибка бронирования");
        }
        
        console.log("✅ Бронирование успешно:", result);
        
        // Форматируем дату для отображения
        const startDate = new Date(start_datetime);
        const endDate = new Date(end_datetime);
        
        alert(`✅ Бронирование успешно создано!\n\n` +
              `Станция: ${selectedConnector.station_name}\n` +
              `Разъем #${selectedConnector.connector_number} (${selectedConnector.connector_type})\n` +
              `Время: ${startDate.toLocaleString()} - ${endDate.toLocaleString()}\n` +
              `Цена: ${selectedConnector.price_per_kwh} ₽/кВт·ч\n\n` +
              `Статус: Ожидает подтверждения (действительно 15 минут)`);
        
        // Опционально: очистить форму или обновить данные
        // form.reset();
        // stationsContainer.innerHTML = '<option value="">Выберите станцию</option>';
        // clearStationInfo();
        
    } catch (error) {
        console.error("❌ Ошибка бронирования:", error);
        alert(`❌ Ошибка бронирования: ${error.message}`);
    }
});

// ========================
// 7. ДОПОЛНИТЕЛЬНО: ОБНОВЛЕНИЕ ЦЕНЫ ПРИ ВЫБОРЕ СТАНЦИИ
// ========================

// Функция для обновления цены при выборе конкретного разъема (если нужно)
function updatePriceForConnector(connectorId) {
    const connector = lastSearchData.availableConnectors.find(c => c.id === connectorId);
    if (connector && stationPrice) {
        stationPrice.textContent = `${connector.price_per_kwh} ₽/кВт·ч`;
    }
}