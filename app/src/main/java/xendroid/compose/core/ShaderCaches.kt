package xendroid.compose.core

import java.io.File
import java.nio.file.Files

/**
 * One game's shader and pipeline caches, as the core lays them out under its cache root
 * (gpu/shader_storage.h, vulkan_pipeline_cache.cc): shaders/shareable/<ID>.xsh (the guest's
 * shader microcode), shaders/shareable/<ID>.fsi|fbo.vk.xpso (pipeline descriptions) and
 * shaders/local/<ID>.vk.bin, with other drivers' copies kept aside as <ID>.<tag>.vk.bin.
 * Clearing removes only those files: they are rebuilt on the next start. The guest's own
 * cache partitions (cache0/cache1) hold game data, not shaders, and are never touched.
 */
object ShaderCaches {
    private val titlePattern = Regex("[0-9A-F]{8}")
    private val cacheFileTitle = Regex("^([0-9A-F]{8})\\.")
    /** 4 GiB soft cap across all titles' shader/pipeline caches to prevent unbounded storage growth. */
    const val DEFAULT_BUDGET_BYTES: Long = 4L * 1024L * 1024L * 1024L

    /** The core's cache root (xendroid_emu.cpp): <storage root>/cache, or Storage|cache_root,
     *  a relative one under the storage root. */
    fun cacheRoot(storageRoot: File, configured: String?): File {
        val value = configured?.trim()?.removeSurrounding("\"")?.trim().orEmpty()
        if (value.isEmpty()) return File(storageRoot, "cache")
        val path = File(value)
        return if (path.isAbsolute) path else File(storageRoot, value)
    }

    /** The title's cache files, regular files only (never a link out of the cache). */
    fun files(cacheRoot: File, titleId: String): List<File> {
        val id = titleId.uppercase()
        require(titlePattern.matches(id)) { "Invalid Title ID" }
        val shaders = File(cacheRoot, "shaders")
        return listOf("shareable", "local").flatMap { folder ->
            val dir = File(shaders, folder)
            if (Files.isSymbolicLink(shaders.toPath()) || Files.isSymbolicLink(dir.toPath())) return@flatMap emptyList<File>()
            dir.listFiles().orEmpty().filter { file ->
                file.name.startsWith("$id.") && !Files.isSymbolicLink(file.toPath()) && file.isFile
            }
        }.sortedBy { it.path }
    }

    fun trimForLaunch(cacheRoot: File, title: String?, budgetBytes: Long = DEFAULT_BUDGET_BYTES): Cleared {
        val id = title?.trim()?.uppercase()?.takeIf { it != "00000000" && titlePattern.matches(it) }
            ?: return Cleared(0, 0, 0)
        return trimToBudget(cacheRoot, budgetBytes, id)
    }

    data class Cleared(val files: Int, val bytes: Long, val failed: Int)

    fun clear(cacheRoot: File, titleId: String): Cleared {
        var removed = 0
        var bytes = 0L
        var failed = 0
        for (file in files(cacheRoot, titleId)) {
            val size = file.length()
            if (file.delete()) {
                removed++
                bytes += size
            } else {
                failed++
            }
        }
        return Cleared(removed, bytes, failed)
    }

    /**
     * Evicts the least-recently-modified titles' shader/pipeline caches until total size under
     * `<cacheRoot>/shaders/{shareable,local}` fits within [budgetBytes]. Never touches guest cache
     * partitions (`cache0`/`cache1`), saves, symlinks, or [keepTitleId].
     */
    fun trimToBudget(cacheRoot: File, budgetBytes: Long = DEFAULT_BUDGET_BYTES, keepTitleId: String? = null): Cleared {
        if (budgetBytes < 0L) return Cleared(0, 0, 0)
        val keep = keepTitleId?.uppercase()?.takeIf { titlePattern.matches(it) }
        val shaders = File(cacheRoot, "shaders")
        val byTitle = LinkedHashMap<String, MutableList<File>>()
        for (folder in listOf("shareable", "local")) {
            val directory = File(shaders, folder)
            if (Files.isSymbolicLink(shaders.toPath()) || Files.isSymbolicLink(directory.toPath())) continue
            for (file in directory.listFiles().orEmpty()) {
                if (Files.isSymbolicLink(file.toPath()) || !file.isFile) continue
                if (!file.name.endsWith(".vk.bin") && !file.name.endsWith(".vk.xpso") && !file.name.endsWith(".xsh")) continue
                val id = cacheFileTitle.find(file.name.uppercase())?.groupValues?.get(1) ?: continue
                byTitle.getOrPut(id) { ArrayList() }.add(file)
            }
        }
        // Refresh the active title in the same directory pass, even below budget.
        val now = System.currentTimeMillis()
        if (keep != null) byTitle[keep]?.forEach { it.setLastModified(now) }
        var totalBytes = byTitle.values.sumOf { group -> group.sumOf(File::length) }
        if (totalBytes <= budgetBytes) return Cleared(0, 0, 0)

        val candidates = byTitle.entries
            .filter { it.key != keep }
            .sortedBy { entry -> entry.value.maxOfOrNull(File::lastModified) ?: 0L }

        var removed = 0
        var bytes = 0L
        var failed = 0
        for ((_, group) in candidates) {
            if (totalBytes <= budgetBytes) break
            for (file in group) {
                val size = file.length()
                if (file.delete()) {
                    removed++
                    bytes += size
                    totalBytes -= size
                } else {
                    failed++
                }
            }
        }
        return Cleared(removed, bytes, failed)
    }
}
