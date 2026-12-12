package xendroid.compose.ui.design

import androidx.compose.animation.core.Animatable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.runtime.collectAsState
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import xendroid.compose.R

/** Cache the light gradients and read the motion only during drawing. */
@Composable
fun Modifier.zephyrBackdrop(animated: Boolean = true): Modifier {
    val c = Xd.colors
    val phase = remember { Animatable(if (animated) 0f else 1f) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle.currentStateFlow.collectAsState()
    LaunchedEffect(animated, lifecycle.value) {
        if (!animated) phase.snapTo(1f)
        else if (lifecycle.value.isAtLeast(Lifecycle.State.RESUMED)) {
            phase.animateTo(1f, tween(650))
        }
    }
    return drawWithCache {
        val base = Brush.verticalGradient(listOf(c.bg, c.dyn, c.bg))
        val center = Offset(size.width * .78f, size.height * .31f)
        val radius = size.maxDimension.coerceAtLeast(1f) * .48f
        val glow = Brush.radialGradient(
            listOf(c.acc.copy(alpha = .19f), Color.Transparent), center, radius)
        val stroke = Stroke(.8.dp.toPx())
        onDrawBehind {
            drawRect(base)
            val progress = phase.value
            drawRect(glow, alpha = progress)
            for (ring in 1..3) {
                drawCircle(c.acc.copy(alpha = .075f * progress),
                    radius * (.24f * ring + .05f * progress), center, style = stroke)
            }
        }
    }
}

/** Shared surface for cards, navigation and settings. */
@Composable
fun Modifier.zephyrSurface(shape: Shape = ZephyrPanelShape, emphasized: Boolean = false): Modifier {
    val c = Xd.colors
    val top = if (emphasized) c.s3 else c.s2
    val edge = if (emphasized) c.acc.copy(alpha = .47f) else c.line2.copy(alpha = .56f)
    return clip(shape)
        .background(Brush.verticalGradient(listOf(top, c.s1)))
        .border(1.dp, Brush.verticalGradient(listOf(edge, c.line)), shape)
}

/** Shared Zephyr-Mobile emblem, without a second decorative ring or runtime animation. */
@Composable
fun ZephyrOrbitMark(size: Dp = 44.dp, modifier: Modifier = Modifier) {
    Image(painterResource(R.drawable.zephyr_brand_mark), null, modifier.size(size))
}

/** Fine silver separator shared by touch and controller navigation. */
@Composable
fun ZephyrChromeDivider(modifier: Modifier = Modifier) {
    val c = Xd.colors
    Box(modifier.fillMaxWidth().height(1.dp).background(Brush.horizontalGradient(
        listOf(c.line, c.chrome.copy(alpha = .38f), c.line),
    )))
}
