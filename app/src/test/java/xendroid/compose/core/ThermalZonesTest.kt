package xendroid.compose.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ThermalZonesTest {
    @Test fun ignoresQualcommBatterySocAndMirrorZones() {
        val types = listOf(
            "battery",        // 0
            "soc",            // 1 (Qualcomm battery % — NOT temperature!)
            "cpu-0-0-usr",    // 2
            "cpu-0-0-step",   // 3 (mirror)
            "cpu-1-0-lowf",   // 4 (mirror)
            "gpu-usr",        // 5
            "bcl-cpu0",       // 6 (power limit)
            "tsens_tz_sensor0", // 7
        )
        assertEquals(listOf(2, 5), ThermalZones.socZones(types))
    }

    @Test fun fallsBackToTsensOrSocThermalWhenNoDieZones() {
        val types = listOf("battery", "soc", "soc-thermal", "tsens_tz_sensor1")
        assertEquals(listOf(2, 3), ThermalZones.socZones(types))
    }

    @Test fun supportsExynosDieNames() {
        val types = listOf("BIG", "MID", "LITTLE", "G3D", "soc")
        assertEquals(listOf(0, 1, 2, 3), ThermalZones.socZones(types))
    }

    @Test fun parsesCelsiusAndRejectsInvalidValues() {
        assertEquals(62.5f, ThermalZones.celsius("62500\n"))
        assertEquals(58f, ThermalZones.celsius("58"))
        assertNull(ThermalZones.celsius("0"))
        assertNull(ThermalZones.celsius("-40000"))
        assertNull(ThermalZones.celsius("140000"))
        assertNull(ThermalZones.celsius("not-a-number"))
    }
}
