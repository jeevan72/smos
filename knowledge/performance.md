# Slow Linux desktop: performance troubleshooting

If the OS is slow, sluggish, lagging or freezing, inspect memory, swap, CPU load and free disk space before changing settings. The assistant collects free -h, uptime, df -h / and a bounded process listing on demand. A single snapshot suggests hypotheses; it does not establish the cause.

Close unused applications and compare responsiveness. Check whether swapping coincides with freezes. If local AI inference coincides with high CPU or memory pressure, stop the current generation or select a smaller installed model. Avoid running several models concurrently. Do not disable swap or system services as a generic speed fix.

On GNOME, Settings > Accessibility offers Reduced Animation on supported versions. Review startup applications individually. Change one setting at a time and verify the same workload afterward. Do not clear system caches as a routine performance fix.
