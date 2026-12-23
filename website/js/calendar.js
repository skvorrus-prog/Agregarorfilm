/**
 * Release calendar grid and day selection.
 */

export class ReleaseCalendar {
  constructor(containerId, onDateSelected) {
    this.container = document.getElementById(containerId);
    this.onDateSelected = onDateSelected;
    this.currentDate = new Date();
    this.calendarCounts = {};
    this.selectedDate = null;
  }

  setCounts(counts) {
    this.calendarCounts = counts || {};
    this.render();
  }

  setSelectedDate(dateStr) {
    this.selectedDate = dateStr || null;
    if (!this.container) return;
    this.container.querySelectorAll('.cal-day-cell[data-date]').forEach(cell => {
      cell.classList.toggle('selected', cell.getAttribute('data-date') === this.selectedDate);
    });
  }

  prevMonth() {
    this.currentDate.setMonth(this.currentDate.getMonth() - 1);
    this.render();
  }

  nextMonth() {
    this.currentDate.setMonth(this.currentDate.getMonth() + 1);
    this.render();
  }

  render() {
    if (!this.container) return;

    const year = this.currentDate.getFullYear();
    const month = this.currentDate.getMonth();
    const monthNames = [
      "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
      "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"
    ];

    const firstDay = new Date(year, month, 1);
    const lastDay = new Date(year, month + 1, 0);

    // Monday as 0, Sunday as 6
    let startingDay = firstDay.getDay() - 1;
    if (startingDay === -1) startingDay = 6;

    const totalDays = lastDay.getDate();

    let html = `
      <div class="calendar-wrap">
        <div class="calendar-header">
          <button id="cal-prev" class="tab-btn cal-nav-btn" aria-label="Предыдущий месяц">
            <span class="cal-nav-full">← Предыдущий</span><span class="cal-nav-short">‹</span>
          </button>
          <h2 class="cal-month-title">${monthNames[month]} ${year}</h2>
          <button id="cal-next" class="tab-btn cal-nav-btn" aria-label="Следующий месяц">
            <span class="cal-nav-full">Следующий →</span><span class="cal-nav-short">›</span>
          </button>
        </div>
        <div class="calendar-grid">
          <div class="cal-weekday">Пн</div>
          <div class="cal-weekday">Вт</div>
          <div class="cal-weekday">Ср</div>
          <div class="cal-weekday">Чт</div>
          <div class="cal-weekday">Пт</div>
          <div class="cal-weekday">Сб</div>
          <div class="cal-weekday">Вс</div>
    `;

    // Empty cells before start
    for (let i = 0; i < startingDay; i++) {
      html += `<div class="cal-day-cell other-month"></div>`;
    }

    const todayStr = new Date().toISOString().slice(0, 10);

    for (let day = 1; day <= totalDays; day++) {
      const mm = String(month + 1).padStart(2, "0");
      const dd = String(day).padStart(2, "0");
      const dateKey = `${year}-${mm}-${dd}`;
      const count = this.calendarCounts[dateKey] || 0;
      const isToday = (dateKey === todayStr);
      const isSelected = (dateKey === this.selectedDate);
      const cls = [
        'cal-day-cell',
        isToday ? 'today' : '',
        isSelected ? 'selected' : '',
        count > 0 ? 'has-releases' : ''
      ].filter(Boolean).join(' ');

      html += `
        <div class="${cls}" data-date="${dateKey}">
          <span class="cal-day-num">${day}</span>
          ${count > 0 ? `<span class="cal-day-count" title="${count} ${this._formatReleases(count)}"><span class="cal-count-num">${count}</span><span class="cal-count-word"> ${this._formatReleases(count)}</span></span>` : ''}
        </div>
      `;
    }

    html += `</div></div>`;
    this.container.innerHTML = html;

    // Attach listeners
    this.container.querySelector("#cal-prev")?.addEventListener("click", () => this.prevMonth());
    this.container.querySelector("#cal-next")?.addEventListener("click", () => this.nextMonth());

    this.container.querySelectorAll(".cal-day-cell[data-date]").forEach(cell => {
      cell.addEventListener("click", () => {
        const d = cell.getAttribute("data-date");
        if (this.onDateSelected && d) {
          this.setSelectedDate(d);
          this.onDateSelected(d);
        }
      });
    });
  }

  _formatReleases(c) {
    if (c % 10 === 1 && c % 100 !== 11) return "релиз";
    if ([2, 3, 4].includes(c % 10) && ![12, 13, 14].includes(c % 100)) return "релиза";
    return "релизов";
  }
}
