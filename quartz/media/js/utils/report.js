import ko from "knockout";
import arches from "arches";
import { generateArchesURL } from "@/arches/utils/generate-arches-url.ts";

const standardizeNode = (obj) => {
    if (obj) {
        const keys = Object.keys(obj);
        keys.forEach((x) => {
            obj[x.toLowerCase().trim()] = obj[x];
        });
    }
};

const getRawNodeValue = (resource, ...args) => {
    let rootNode = resource;
    let testPaths = undefined;

    if (typeof args?.[0] == "object") {
        testPaths = args[0]?.testPaths;
    } else {
        testPaths = [args];
    }

    for (const path of testPaths) {
        let node = rootNode;
        for (let i = 0; i < path.length; ++i) {
            standardizeNode(node);
            const pathComponent = path[i];
            node = node?.[pathComponent];
        }
        if (node) {
            return node;
        }
    }
};

const deleteTile = async (tileid, card) => {
    const tile = card.tiles().find((y) => tileid == y.tileid);
    if (tile) {
        const tileUrl = generateArchesURL("arches:tile");
        return $.ajax({
            type: "DELETE",
            url: tileUrl,
            data: JSON.stringify(tile.getData()),
            success: () => {
                const tiles = card.tiles();
                const tileIndex = tiles.indexOf(tile);
                tiles.splice(tileIndex, 1);
                card.tiles(tiles);
            },
        });
    }
    throw Error("Couldn't delete; tile was not found.");
};
const removedTiles = ko.observableArray();

const checkNestedData = (resource, ...args) => {
    if (!resource) {
        return false;
    }
    for (const key of Object.keys(resource)) {
        if (args.includes(key)) {
            continue;
        }
        const rawValue = getRawNodeValue(resource, key);
        if (!rawValue || typeof rawValue !== "object") {
            continue;
        }
        if (processRawNodeValue(rawValue) != "--") {
            return true;
        } else {
            try {
                if (checkNestedData(rawValue)) {
                    return true;
                }
            } catch (e) {
                console.log(e);
            }
        }
    }
    return false;
};

const processRawNodeValue = (rawValue) => {
    if (typeof rawValue === "string") {
        return rawValue;
    } else if (!rawValue) {
        return "--";
    }
    const nodeValue =
        rawValue?.["@display_value"] || rawValue?.["display_value"];
    const geojson = rawValue?.geojson;
    if (geojson) {
        return geojson;
    }

    if (nodeValue !== undefined && nodeValue !== null && nodeValue !== "") {
        return $(`<span>${nodeValue}</span>`).text();
    } else {
        return "--";
    }
};

const isEmptyCell = (html) =>
    ["", "--"].includes($(`<span>${html}</span>`).text().trim());

const removeTileFromResourceTree = (resourceObj, tileid) => {
    const resourceKeys = Object.keys(resourceObj);
    for (const key of resourceKeys) {
        if (resourceObj[key]?.["@tile_id"] == tileid) {
            delete resourceObj[key];
            break;
        } else if (Array.isArray(resourceObj[key])) {
            for (const item of resourceObj[key]) {
                if (item?.["@tile_id"] == tileid) {
                    const itemIndex = resourceObj[key].indexOf(item);
                    resourceObj[key].splice(itemIndex, 1);
                    break;
                }
            }
        } else if (typeof resourceObj[key] === "object") {
            resourceObj = removeTileFromResourceTree(resourceObj[key], tileid);
        }
    }
    return resourceObj;
};

const NO_DATA = "No data for this resource";

const isEmptyValue = (value) =>
    !value ||
    (Array.isArray(value) && value.length === 0) ||
    (Array.isArray(value?.instance_details) && value.instance_details.length === 0) ||
    (typeof value === "string" && isEmptyCell(value));

const usedCards = ko.observable(null);
const usedNodes = ko.observable(null);

export default {
    usedCards,
    usedNodes,

    // Null usage means "unknown": the report shows everything.
    cardUsed: (name) => {
        const used = usedCards();
        return !used || used.has(name.toLowerCase());
    },

    // Drops key/value entries whose node no resource uses and labels the rest that are empty here;
    // reads usedNodes, so call inside a computed.
    usedEntries: (entries) => {
        const used = usedNodes();
        return entries
            .filter((entry) => !used || !entry.node || used.has(entry.node))
            .map((entry) =>
                isEmptyValue(entry.value)
                    ? { ...entry, type: "kv", value: NO_DATA }
                    : entry
            );
    },

    loadUsedCards: async (resourceid) => {
        usedNodes(null);
        usedCards(null);
        try {
            const response = await fetch(
                `${arches.urls.url_subpath}/report-usage/${resourceid}`
            );
            if (!response.ok) return;
            const usage = await response.json();
            if (!usage.generated_at) return;
            usedNodes(new Set(usage.nodes.map((node) => node.alias)));
            usedCards(new Set(usage.cards.map((card) => card.toLowerCase())));
        } catch (e) {
            console.error("report-usage failed; showing all sections", e);
        }
    },

    defaultTableConfig: {
        responsive: {
            breakpoints: [
                { name: "infinity", width: Infinity },
                { name: "bigdesktop", width: 1900 },
                { name: "meddesktop", width: 1480 },
                { name: "smalldesktop", width: 1280 },
                { name: "medium", width: 1188 },
                { name: "tabletl", width: 1024 },
                { name: "btwtabllandp", width: 848 },
                { name: "tabletp", width: 768 },
                { name: "mobilel", width: 480 },
                { name: "mobilep", width: 320 },
            ],
            details: {
                // Fields that do not fit show under each row, not behind a click; resolved
                // lazily because Responsive may load after this module.
                display: (...args) =>
                    $.fn.dataTable.Responsive.display.childRowImmediate(...args),
                renderer: (api, rowIdx, columns) =>
                    $.fn.dataTable.Responsive.renderer.listHidden()(
                        api,
                        rowIdx,
                        columns.filter((col) => {
                            const alias = api.column(col.columnIndex).header()?.dataset.node;
                            const used = usedNodes();
                            return alias && used ? used.has(alias) : !isEmptyCell(col.data);
                        })
                    ),
            },
        },
        paging: false,
        searching: false,
        scrollCollapse: true,
        info: false,
        // Only date columns sort; other headers stay plain labels. The first matching def wins.
        columnDefs: [
            {
                orderable: true,
                targets: "aher-sortable",
            },
            {
                orderable: false,
                targets: "_all",
            },
        ],
        initComplete: function () {
            const api = this.api();
            const hiddenByUs = new Set();
            const applyColumnVisibility = () => {
                const used = usedNodes();
                api.columns(":not(.aher-table-control)").every(function () {
                    const alias = this.header()?.dataset.node;
                    const hide =
                        alias && used
                            ? !used.has(alias)
                            : this.data().toArray().every((cell) => isEmptyCell(cell));
                    if (hide) {
                        this.visible(false);
                        hiddenByUs.add(this.index());
                    } else if (hiddenByUs.delete(this.index())) {
                        this.visible(true);
                    }
                });
            };
            applyColumnVisibility();
            const subscription = usedNodes.subscribe(applyColumnVisibility);
            api.on("destroy", () => subscription.dispose());
        },
    },

    removedTiles: removedTiles,

    toggleVisibility: (observable) => {
        observable(!observable());
    },

    deleteTile: async (tileid, card, ...params) => {
        try {
            await deleteTile(tileid, card);
        } catch (e) {
            console.log(e);
            return;
        }

        const resource = params?.find(
            (param) =>
                ko.isObservable(param) &&
                Object.keys(ko.toJS(param)).some(
                    (key) => ko.toJS(param)[key]?.["@tile_id"] == tileid
                )
        );
        if (resource) {
            const resourceValue = ko.toJS(resource);
            resource(removeTileFromResourceTree(resourceValue, tileid));
        }

        const eventTarget = params?.find((param) => param?.target)?.target;
        if (eventTarget) {
            removedTiles.push(tileid);
            $(eventTarget)
                .closest("table")
                .DataTable()
                .row($(eventTarget).closest("tr"))
                .remove()
                .draw();
        }
    },

    editTile: function (tileid, card) {
        if (card) {
            const tile = card.tiles().find((y) => tileid == y.tileid);
            if (tile) {
                tile.selected(true);
            }
        }
    },

    checkCardsAvailable: function (cards) {
        if (Object.keys(cards).length > 0) {
            return true;
        }
    },

    addNewTile: async (card) => {
        let currentCard = card;
        if (card.parentCard && !card.parent?.tileid) {
            await card.parentCard.saveParentTile();
            currentCard = card.parentCard
                .tiles()?.[0]
                .cards.find((x) => x.nodegroupid == card.nodegroupid);
        }
        currentCard.canAdd()
            ? currentCard.selected(true)
            : currentCard.tiles()[0].selected(true);
        if (
            currentCard.cardinality == "n" ||
            (currentCard.cardinality == "1" && !currentCard.tiles().length)
        ) {
            const currentSubscription = currentCard.selected.subscribe(
                function () {
                    currentCard.showForm(true);
                    currentSubscription.dispose();
                }
            );
        }
    },

    createCardDictionary: (cards) => {
        cards = ko.unwrap(cards);
        if (!cards) {
            return;
        }
        const dictionary = {};
        for (const card of cards) {
            dictionary[card.model.name()] = card;
        }
        standardizeNode(dictionary);
        return dictionary;
    },

    getRawNodeValue: getRawNodeValue,

    processRawValue: processRawNodeValue,

    // getResourceLink returns the correct URL depending on context:
    // - resource editor URL when viewing a resource in the editor
    // - report URL when viewing a published report
    getResourceLink: (node) => {
        if (node) {
            const resourceId =
                node?.resourceId || node?.instance_details?.[0]?.resourceId;
            if (resourceId) {
                const urlPathname = window.location.pathname;
                try {
                    if (urlPathname.includes("resource")) {
                        return generateArchesURL("arches:resource_editor", { resourceid: resourceId });
                    } else {
                        return generateArchesURL("arches:resource_report", { resourceid: resourceId });
                    }
                } catch (_e) {
                    return `/report/${resourceId}`;
                }
            }
        }
    },

    getFileName: (node) => {
        if (node) {
            return node?.file_details?.[0].name;
        }
    },

    getTileId: (node) => {
        if (node) {
            return node?.["@tile_id"];
        }
    },

    getNodeValue: (resource, ...args) => {
        const rawValue = getRawNodeValue(resource, ...args);
        return processRawNodeValue(rawValue);
    },

    nestedDataExists: checkNestedData,
};
