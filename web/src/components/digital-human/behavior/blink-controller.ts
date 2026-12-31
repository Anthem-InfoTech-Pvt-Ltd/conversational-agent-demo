/** Independent natural blinking controller (3–7s random intervals + double blinks). */
export class BlinkController {
  private nextBlinkAt = 2.4
  private timer = 0
  private duration = 0.14
  public value = 0

  trigger(elapsed: number, double = false) {
    this.duration = 0.13 + Math.random() * 0.03
    this.timer = this.duration
    if (double) this.nextBlinkAt = elapsed + 0.28
  }

  update(elapsed: number, dt: number, focused: boolean): number {
    if (elapsed >= this.nextBlinkAt) {
      this.duration = 0.115 + Math.random() * 0.055
      this.timer = this.duration
      const dbl = !focused && Math.random() > 0.78
      // Slightly less frequent blinking when focused on reading monitor/details
      const baseWait = focused ? 4.2 + Math.random() * 3.8 : 3.0 + Math.random() * 4.0
      this.nextBlinkAt = dbl ? elapsed + 0.27 : elapsed + baseWait
    }
    if (this.timer > 0) {
      this.timer = Math.max(0, this.timer - dt)
      this.value = this.timer > this.duration * 0.34 ? 1 : 0
    } else {
      this.value = 0
    }
    return this.value
  }
}
