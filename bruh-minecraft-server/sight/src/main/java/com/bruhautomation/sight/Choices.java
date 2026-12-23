package com.bruhautomation.sight;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.format.NamedTextColor;
import net.kyori.adventure.text.format.TextDecoration;
import org.bukkit.Bukkit;
import org.bukkit.Material;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.inventory.InventoryClickEvent;
import org.bukkit.event.inventory.InventoryCloseEvent;
import org.bukkit.event.inventory.InventoryDragEvent;
import org.bukkit.event.inventory.InventoryType;
import org.bukkit.inventory.Inventory;
import org.bukkit.inventory.InventoryHolder;
import org.bukkit.inventory.ItemStack;
import org.bukkit.inventory.meta.ItemMeta;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * A question put to one player as a page of two or three items to tap, for
 * where there is no room for the companion's pads: inside a build, on a
 * path, in a protected place.
 *
 * <p>It is a chest page that belongs to no chest, so it changes no block,
 * and a Bedrock player gets it as their own kind of page through Geyser.
 * Every click and drag while it is open is cancelled: nothing can be put in
 * or taken out of it, or moved in the player's own inventory beneath it.
 *
 * <p>The panel asks by an id of its own ({@code POST /v1/choice}) and then
 * asks after that id until something has come of it.
 */
final class Choices implements Listener {

    static final int SLOTS = 27;                  // the one size every client draws as it is
    static final int[] TWO = {11, 15};
    static final int[] THREE = {11, 13, 15};
    static final int TITLE_CHARS = 60;
    static final int LABEL_CHARS = 40;
    static final long KEEP_MS = 10 * 60_000;      // a finished one is remembered this long

    /** The page itself, known by its holder: no other inventory has one. */
    static final class Page implements InventoryHolder {
        Inventory inventory;
        UUID player;
        int[] slots;
        Integer picked;
        boolean closed;
        boolean taken;                        // not by their own hand
        long at = System.currentTimeMillis();

        @Override
        public Inventory getInventory() {
            return inventory;
        }
    }

    private final BruhSight plugin;
    private final Map<String, Page> pages = new LinkedHashMap<>();

    Choices(BruhSight plugin) {
        this.plugin = plugin;
    }

    void start() {
        Bukkit.getPluginManager().registerEvents(this, plugin);
    }

    void stop() {
        for (Page page : pages.values()) {
            shut(page);
        }
        pages.clear();
    }

    /**
     * On the server thread. {@code {id}} says what has come of a page,
     * {@code {id, close: true}} takes it away, and {@code {id, player,
     * title, options: [{label, items: [id, …]}]}} opens it once, whatever
     * it is asked again. Answers {@code {state}}: open, picked (with its
     * {@code index}), closed (they shut it), gone (not playing, or something
     * else took it from them), busy (they are in the middle of something:
     * ask again) or unknown.
     */
    Map<String, Object> choice(JsonObject req) throws BruhSight.BadRequest {
        String id = Thoughts.str(req, "id", "");
        if (id.isEmpty() || id.length() > 64) {
            throw new BruhSight.BadRequest("id names the question");
        }
        long now = System.currentTimeMillis();
        pages.values().removeIf(p -> (p.closed || p.picked != null) && now - p.at > KEEP_MS);
        Page page = pages.get(id);
        if (page != null) {
            if (req.has("close") && req.get("close").getAsBoolean()) {
                shut(page);
            }
            return state(page);
        }
        if (!req.has("options")) {
            return Map.of("state", "unknown");
        }
        Player player = Bukkit.getPlayerExact(Thoughts.str(req, "player", ""));
        if (player == null) {
            return Map.of("state", "gone");
        }
        if (busy(player)) {
            return Map.of("state", "busy");
        }
        page = page(player, req);
        // Another plugin may refuse the opening, and then nothing was shown.
        if (player.openInventory(page.inventory) == null) {
            return Map.of("state", "busy");
        }
        pages.put(id, page);
        return state(page);
    }

    /** In the middle of something a page would take out of their hands: a
     *  chest they have open, a bed, a fall under an elytra. */
    private static boolean busy(Player player) {
        InventoryType open = player.getOpenInventory().getType();
        return player.isDead() || player.isSleeping() || player.isGliding()
                || !(open == InventoryType.CRAFTING || open == InventoryType.CREATIVE);
    }

    private static Page page(Player player, JsonObject req) throws BruhSight.BadRequest {
        List<ItemStack> items = new ArrayList<>();
        try {
            for (JsonElement e : req.getAsJsonArray("options")) {
                items.add(item(e.getAsJsonObject()));
            }
        } catch (IllegalStateException | ClassCastException e) {
            throw new BruhSight.BadRequest("options is a list of {label, items}");
        }
        if (items.size() < 2 || items.size() > 3) {
            throw new BruhSight.BadRequest("two or three options");
        }
        Page page = new Page();
        page.player = player.getUniqueId();
        page.slots = items.size() == 2 ? TWO : THREE;
        page.inventory = Bukkit.createInventory(page, SLOTS,
                Component.text(Thoughts.clip(Thoughts.str(req, "title", ""), TITLE_CHARS)));
        for (int i = 0; i < items.size(); i++) {
            page.inventory.setItem(page.slots[i], items.get(i));
        }
        return page;
    }

    private static ItemStack item(JsonObject option) {
        Material material = Material.PAPER;
        for (JsonElement e : option.getAsJsonArray("items")) {
            // A picture can be a block that is no item (water): the next one is.
            Material m = Material.matchMaterial(e.getAsString());
            if (m != null && m.isItem() && !m.isAir()) {
                material = m;
                break;
            }
        }
        ItemStack stack = new ItemStack(material);
        ItemMeta meta = stack.getItemMeta();
        meta.displayName(Component.text(Thoughts.clip(Thoughts.str(option, "label", ""), LABEL_CHARS),
                NamedTextColor.WHITE).decoration(TextDecoration.ITALIC, false));
        stack.setItemMeta(meta);
        return stack;
    }

    private static Map<String, Object> state(Page page) {
        return page.picked != null ? Map.of("state", "picked", "index", page.picked)
                : Map.of("state", page.taken ? "gone" : page.closed ? "closed" : "open");
    }

    private static void shut(Page page) {
        page.closed = true;
        Player player = Bukkit.getPlayer(page.player);
        if (player != null && player.getOpenInventory().getTopInventory().getHolder() == page) {
            player.closeInventory();
        }
    }

    // -- the player's side --------------------------------------------------

    @EventHandler(priority = EventPriority.HIGHEST)
    public void onClick(InventoryClickEvent e) {
        if (!(e.getView().getTopInventory().getHolder() instanceof Page page)) {
            return;
        }
        e.setCancelled(true);
        if (page.picked != null || page.closed) {
            return;
        }
        for (int i = 0; i < page.slots.length; i++) {
            if (e.getRawSlot() == page.slots[i]) {
                page.picked = i;
                page.at = System.currentTimeMillis();
                // An inventory is not closed from inside its own click.
                Bukkit.getScheduler().runTask(plugin, () -> shut(page));
                return;
            }
        }
    }

    @EventHandler(priority = EventPriority.HIGHEST)
    public void onDrag(InventoryDragEvent e) {
        if (e.getView().getTopInventory().getHolder() instanceof Page) {
            e.setCancelled(true);
        }
    }

    /** Shut by them, or taken from them: they left, died or were moved. */
    @EventHandler
    public void onClose(InventoryCloseEvent e) {
        if (e.getInventory().getHolder() instanceof Page page) {
            page.taken = !page.closed && page.picked == null
                    && e.getReason() != InventoryCloseEvent.Reason.PLAYER;
            page.closed = true;
            page.at = System.currentTimeMillis();
        }
    }
}
