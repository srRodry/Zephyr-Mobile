package xendroid.compose.core

import java.io.File
import java.util.Locale

/**
 * Selects thermal zones that represent actual CPU/GPU die temperature.
 *
 * Adapted from Xenolith's HudSources: Qualcomm exposes a zone named literally "soc" that holds
 * the battery state-of-charge in percent (100 when full, easily misread as 100 °C), along with
 * mirror zones ("-step", "-lowf") and power-limit zones ("bcl", "lmh").
 */
object ThermalZones {
    private val NOT_SOC_TEMPERATURE = listOf("bcl", "socd", "batt", "chg", "charger", "skin", "usb", "ibat", "vbat", "lmh")
    private val EXYNOS_DIE = setOf("big", "mid", "little", "g3d")
    private val MIRRORS = listOf("-step", "-lowf")

    fun socZones(types: List<String>): List<Int> {
        val named = types.map { it.trim().lowercase(Locale.ROOT) }
        val usable = named.indices.filter { i ->
            val t = named[i]
            t.isNotEmpty() && t != "soc" && NOT_SOC_TEMPERATURE.none { it in t }
        }
        val die = usable.filter { i -> "cpu" in named[i] || "gpu" in named[i] || named[i] in EXYNOS_DIE }
        if (die.isNotEmpty()) {
            val real = die.filter { i -> MIRRORS.none { named[i].endsWith(it) } }
            return real.ifEmpty { die }
        }
        return usable.filter { i -> "soc" in named[i] || "tsens" in named[i] }
    }

    fun celsius(raw: String?): Float? {
        val value = raw?.trim()?.toFloatOrNull() ?: return null
        val degrees = if (value >= 1000f || value <= -1000f) value / 1000f else value
        return degrees.takeIf { it in 10f..125f }
    }
}

/** Picks the SoC thermal zones once, then only reads their temp files. */
class SocThermometer(private val root: File = File("/sys/class/thermal")) {
    private val zones: List<File> by lazy {
        runCatching {
            val all = root.listFiles { f -> f.name.startsWith("thermal_zone") }.orEmpty()
                .sortedBy { it.name.removePrefix("thermal_zone").toIntOrNull() ?: Int.MAX_VALUE }
            val types = all.map { runCatching { File(it, "type").readText() }.getOrDefault("") }
            ThermalZones.socZones(types).map { File(all[it], "temp") }
        }.getOrDefault(emptyList())
    }

    fun read(): Float? =
        zones.mapNotNull { zone -> ThermalZones.celsius(runCatching { zone.readText() }.getOrNull()) }.maxOrNull()
}
