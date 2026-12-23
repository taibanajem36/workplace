export function linkTimedDuration(start, end, duration) {
  let calculated = false;
  let updating = false;

  function update() {
    if (start.value && end.value && end.value > start.value) {
      const [startHour, startMinute] = start.value.split(":").map(Number);
      const [endHour, endMinute] = end.value.split(":").map(Number);
      const minutes = (endHour * 60 + endMinute) - (startHour * 60 + startMinute);
      duration.value = String(minutes);
      calculated = true;
    } else if (calculated) {
      duration.value = "";
      calculated = false;
    } else {
      return;
    }
    updating = true;
    duration.dispatchEvent(new Event("input", { bubbles: true }));
    updating = false;
  }

  start.addEventListener("input", update);
  end.addEventListener("input", update);
  duration.addEventListener("input", () => {
    if (!updating) calculated = false;
  });
  return () => { calculated = false; };
}
