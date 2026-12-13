import math
import numpy
import heapq

# a data container object for the taxi's internal list of fares. This
# tells the taxi what fares are available to what destinations at
# what price, and whether they have been bid upon or allocated. The
# origin is notably missing: that's because the Taxi will keep this
# in a dictionary indexed by fare origin, so we don't need to duplicate that
# here.
class FareInfo:

      def __init__(self, destination, price):

          self.destination = destination
          self.price = price
          # bid is a ternary value: -1 = no, 0 = undecided, 1 = yes indicating whether this
          # taxi has bid for this fare. 
          self.bid = 0
          self.allocated = False


''' A Taxi is an agent that can move about the world it's in and collect fares. All taxis have a
    number that identifies them uniquely to the dispatcher. Taxis have a certain amount of 'idle'
    time they're willing to absorb, but beyond that, they go off duty since it seems to be a waste
    of time to stick around. Eventually, they might come back on duty, but it usually won't be for
    several hours. A Taxi also expects a map of the service area which forms part of its knowledge
    base. Taxis start from some fixed location in the world. Note that they can't just 'appear' there:
    any real Node in the world may have traffic (or other taxis!) there, and if its start node is
    unavailable, the taxi won't enter the world until it is. Taxis collect revenue for fares, and 
    each minute of active time, whether driving, idle, or conducting a fare, likewise costs them £1.
'''           
class Taxi:
      
      # message type constants
      FARE_ADVICE = 1
      FARE_ALLOC = 2
      FARE_PAY = 3
      FARE_CANCEL = 4

      '''constructor. The only required arguments are the world the taxi operates in and the taxi's number.
         optional arguments are:
         idle_loss - how much cost the taxi is prepared to absorb before going off duty. 256 gives about 4
         hours of life given nothing happening. Loss is cumulative, so if a taxi was idle for 120 minutes,
         conducted a fare over 20 minutes for a net gain to it of 40, then went idle for another 120 minutes,
         it would have lost 200, leaving it with only £56 to be able to absorb before going off-duty.
         max_wait - this is a heuristic the taxi can use to decide whether a fare is even worth bidding on.
         It is an estimate of how many minutes, on average, a fare is likely to wait to be collected.
         on_duty_time - this says at what time the taxi comes on duty (default is 0, at the start of the 
         simulation)
         off_duty_time - this gives the number of minutes the taxi will wait before returning to duty if
         it goes off (default is 0, never return)
         service_area - the world can optionally populate the taxi's map at creation time.
         start_point - this gives the location in the network where the taxi will start. It should be an (x,y) tuple.
         default is None which means the world will randomly place the Taxi somewhere on the edge of the service area.
      '''
      def __init__(self, world, taxi_num, idle_loss=256, max_wait=50, on_duty_time=0, off_duty_time=0, service_area=None, start_point=None, traffic_planning=False, expected_bidding=True):

          self._world = world
          self.number = taxi_num
          self.onDuty = False
          self._onDutyTime = on_duty_time
          self._offDutyTime = off_duty_time
          self._onDutyPos = start_point
          self._dailyLoss = idle_loss
          self._maxFareWait = max_wait
          self._account = 0
          self._loc = None         # Node where taxi is currently
          self._direction = -1     # incoming direction in current node
          self._nextLoc = None     # next Node taxi has been admitted to
          self._nextDirection = -1 # expected incoming direction in successor Node
          self.admitted = False    # does the Taxi have admission (green light) to _nextLoc?
          self._entryAttempts = 0  # number of times the Taxi has tried to enter a node. Used to determine when to abandon.
          # this contains a Fare (object) that the taxi has picked up. You use the functions pickupFare()
          # and dropOffFare() in a given Node to collect and deliver a fare
          self._passenger = None
          # the map is a dictionary of nodes indexed by (x,y) pair. Each entry is a dictionary of (x,y) nodes that indexes a 
          # direction and distance. such a structure allows rapid lookups of any node from any other.
          self._map = service_area
          if self._map is None:
              self._map = self._world.exportMap()
          # path is a list of nodes to be traversed on the way from one point to another. The list is
          # in order of traversal, and does NOT have to include every node passed through, if these
          # are incidental (i.e. involve no turns or stops or any other remarkable feature)
          self._path = []
          # pick the first available entry point starting from the top left corner if we don't have a
          # preferred choice when coming on duty
          if self._onDutyPos is None:
             x = 0
             y = 0
             while (x,y) not in self._map and x < self._world.xSize:
                   y += 1
                   if y >= self._world.ySize:
                      y = 0
                      x += self._world.xSize - 1
             if x >= self._world.xSize:
                raise ValueError("This taxi's world has a map which is a closed loop: no way in!")
             self._onDutyPos = (x,y)
          # this dict maintains which fares the Dispatcher has broadcast as available. After a certain
          # period of time, fares should be removed  given that the dispatcher doesn't inform the taxis
          # explicitly that their bid has not been successful. The dictionary is indexed by 
          # a tuple of (time, originx, originy) to be unique, and the expiry can be implemented using a heap queue
          # for priority management. You would do this by initialising a self._fareQ object as:
          # self._fareQ = heapq.heapify(self._fares.keys()) (once you have some fares to consider)

          # the dictionary items, meanwhile, contain a FareInfo object with the price, the destination, and whether 
          # or not this taxi has been allocated the fare (and thus should proceed to collect them ASAP from the origin)
          self._availableFares = {}
          self._trafficPlanning = traffic_planning
          self._trafficCounts = {}
          self._trafficState = {}
          self._trafficDelay = {}
          self._lastTrafficObservation = -1
          self._expectedBidding = expected_bidding
          self._bidEstimates = {}

      # This property allows the dispatcher to query the taxi's location directly. It's like having a GPS transponder
      # in each taxi.
      @property
      def currentLocation(self):
          if self._loc is None:
             return (-1,-1)
          return self._loc.index

      # this gets the current pose information as objects. (Useful for networld and Nodes, maybe not so useful for the dispatcher)
      @property
      def curPose(self):
          return (self._loc, self._direction)

      # this property allows the networld and Nodes to query where the taxi thinks it's going to next.
      @property
      def nextPose(self):
          return (self._nextLoc, self._nextDirection) 

      #___________________________________________________________________________________________________________________________
      # methods to populate the taxi's knowledge base

      # get a map if none was provided at the outset
      def importMap(self, newMap):
          # a fresh map can just be inserted
          if self._map is None:
             self._map = newMap
          # but importing a new map where one exists implies adding to the
          # existing one. (Check that this puts in the right values!)
          else:
             for node in newMap.items():
                 neighbours = [(neighbour[1][0],neighbour[0][0],neighbour[0][1]) for neighbour in node[1].items()]
                 self.addMapNode(node[0],neighbours) 
          
      # incrementally add to the map. This can be useful if, e.g. the world itself has a set of
      # nodes incrementally added. It can then call this function on the existing taxis to update
      # their maps.
      def addMapNode(self, coords, neighbours):
          if self._world is None:
             return AttributeError("This Taxi does not exist in any world")
          node = self._world.getNode(coords[0],coords[1])
          if node is None:
             return KeyError("No such node: {0} in this Taxi's service area".format(coords))
          # build up the neighbour dictionary incrementally so we can check for invalid nodes.
          neighbourDict = {}
          for neighbour in neighbours:
              neighbourCoords = (neighbour[1], neighbour[2])
              neighbourNode = self._world.getNode(neighbour[1],neighbour[2])
              if neighbourNode is None:
                 return KeyError("Node {0} expects neighbour {1} which is not in this Taxi's service area".format(coords, neighbour))
              neighbourDict[neighbourCoords] = (neighbour[0],self._world.distance2Node(node, neighbourNode))
          self._map[coords] = neighbourDict

      #---------------------------------------------------------------------------------------------------------------------------
      # automated methods to handle the taxi's interaction with the world. You should not need to change these.

      # comeOnDuty is called whenever the taxi is off duty to bring it into service if desired. Since the relevant
      # behaviour is completely controlled by the _account, _onDutyTime, _offDutyTime and _onDutyPos properties of 
      # the Taxi, you should not need to modify this: all functionality can be achieved in clockTick by changing
      # the desired properties.
      def comeOnDuty(self, time=0):
          if self._world is None:
             return AttributeError("This Taxi does not exist in any world")
          if self._offDutyTime == 0 or (time >= self._onDutyTime and time < self._offDutyTime):
             if self._account <= 0:
                self._account = self._dailyLoss
             self.onDuty = True
             onDutyPose = self._world.addTaxi(self, self._onDutyPos)
             # there is always a chance that the taxi will be refused initial entry. But that doesn't really matter;
             # what this will do is make its *current* location (None, -1) but also its *next* location. This can be
             # easily fixed in the path planner...TODO
             self._nextLoc = onDutyPose[0]
             self._nextDirection = onDutyPose[1]

      # clockTick should handle all the non-driving behaviour, turn selection, stopping, etc. Drive automatically
      # stops once it reaches its next location so that if continuing on is desired, clockTick has to select
      # that action explicitly. This can be done using the turn and continueThrough methods of the node. Taxis
      # can collect fares using pickupFare, drop them off using dropoffFare, bid for fares issued by the Dispatcher
      # using transmitFareBid, and any other internal activity seen as potentially useful. 
      def clockTick(self, world):
          if self._trafficPlanning:
             self._observeTraffic()
          # automatically go off duty if we have absorbed as much loss as we can in a day
          if self._account <= 0 and self._passenger is None:
             print("Taxi {0} is going off-duty".format(self.number))
             self.onDuty = False
             self._offDutyTime = self._world.simTime
          # have we reached our last known destination? Decide what to do now.
          if len(self._path) == 0:
             # obviously, if we have a fare aboard, we expect to have reached their destination,
             # so drop them off.
             if self._passenger is not None:
                if self._loc.dropoffFare(self._passenger, self._direction):
                   self._passenger = None
                # failure to drop off means probably we're not at the destination. But check
                # anyway, and replan if this is the case.
                elif self._passenger.destination != self._loc.index:
                   self._path = self._planPath(self._loc.index, self._passenger.destination)
                   
          # decide what to do about available fares. This can be done whenever, but should be done
          # after we have dropped off fares so that they don't complicate decisions.
          faresToRemove = []
          for fare in self._availableFares.items():
              # remember that availableFares is a dict indexed by (time, originx, originy). A location,
              # meanwhile, is an (x, y) tuple. So fare[0][0] is the time the fare called, fare[0][1]
              # is the fare's originx, and fare[0][2] is the fare's originy, which we can use to
              # build the location tuple.
              origin = (fare[0][1], fare[0][2])
              retry_bid = (self._expectedBidding and fare[1].bid < 0
                           and (self._world.simTime - fare[0][0]) % 5 == 0)
              # much more intelligent things could be done here. This simply naively takes the first
              # allocated fare we have and plans a basic path to get us from where we are to where
              # they are waiting. 
              if len(self._path) == 0 and fare[1].allocated and self._passenger is None:
                 # at the collection point for our next passenger?
                 if self._loc.index[0] == origin[0] and self._loc.index[1] == origin[1]:
                    self._passenger = self._loc.pickupFare(self._direction)
                    # if a fare was collected, we can start to drive to their destination. If they
                    # were not collected, that probably means the fare abandon ed.
                    if self._passenger is not None:
                       self._path = self._planPath(self._loc.index, self._passenger.destination)
                    faresToRemove.append(fare[0])
                 # not at collection point, so determine how to get there
                 else:
                    self._path = self._planPath(self._loc.index, origin)
              # get rid of any unallocated fares that are too stale to be likely customers
              elif self._world.simTime-fare[0][0] > self._maxFareWait:
                   faresToRemove.append(fare[0])
              # may want to bid on available fares. This could be done at any point here, it
              # doesn't need to be a particularly early or late decision amongst the things to do.
              elif fare[1].bid == 0 or retry_bid:
                 if self._bidOnFare(fare[0][0],origin,fare[1].destination,fare[1].price):
                    self._world.transmitFareBid(origin, self)
                    fare[1].bid = 1
                 else:
                    fare[1].bid = -1
          for expired in faresToRemove:
              del self._availableFares[expired]
          # may want to do something active whilst enroute - this simple default version does
          # nothing, but that is probably not particularly 'intelligent' behaviour.
          else:
             pass
       
          # the last thing to do is decrement the account - the fixed 'time penalty'. This is always done at
          # the end so that the last possible time tick isn't wasted e.g. if that was just enough time to
          # drop off a fare.
          self._account -= 1
    
      # called automatically by the taxi's world to update its position. If the taxi has indicated a
      # turn or that it is going straight through (i.e., it's not stopping here), drive will
      # move the taxi on to the next Node once it gets the green light.
      def drive(self): # (self, newPose):
          # if we have no direction yet, we need to get one
          # FIXME does removing this check introduce a bug? <node>.admitted should be all the info we need.
          # if newPose[0] is None and newPose[1] == -1:
          #   self._nextLoc = None
          #   self._nextDirection = -1
          # if we do have a direction, as long as we are not stopping here,
          if self._nextLoc is not None:
             self._entryAttempts += 1 # make an attempt to enter the target location
             admitted2Node = self._nextLoc.admitted(self)  # poll the Node (only once per clock) for admission
             if admitted2Node == 0: # not admitted yet
                # TODO (optional) decide whether to abandon the attempt to enter a node
                # Do we abandon the attempt?
                if not self._abandonNext():
                   return # No. Nothing to do. Exit.
             # if we have the green light to proceed,
             elif admitted2Node > 0:
                nextPose = (None, -1)
                # vacate our old position and occupy our new node.
                if self._loc is None:
                   nextPose = self._nextLoc.occupy(self._nextDirection, self)
                else: nextPose = self._loc.vacate(self._direction, self._nextDirection)
                # managed to occupy the destination location?
                if nextPose[0] == self._nextLoc and nextPose[1] == self._nextDirection:
                   self._entryAttempts = 0               # reset the entry attempt counter
                   self._loc = self._nextLoc             # update our position
                   self._direction = self._nextDirection
                   # not yet at the destination?
                   if len(self._path) > 0:
                      #  if we have reached the next path waypoint, pop it.
                      if self._path[0][0] == self._loc.index[0] and self._path[0][1] == self._loc.index[1]:
                         self._path.pop(0)
                      # otherwise continue straight ahead (as long as this is feasible)
                      else:
                         nextPose = self._loc.continueThrough(self._direction)
                         self._nextLoc = nextPose[0]
                         self._nextDirection = nextPose[1]
                         return
                # TODO another failure case: didn't succeed in occupying. Another check for abandoning the attempt
                elif not self._abandonNext():
                     return
             # all other cases (successfully occupied, decided to abandon, invalid entry request):
             # clear out the destination pose in preparation for computing a new one.
             self._nextLoc = None
             self._nextDirection = -1
                
          # A new next destination is needed. Either get underway or move from an intermediate waypoint.
          # Both of these could be a change of direction. The logic above falls through to this test unless
          # the 'straight ahead' condition was met.
          if self._nextLoc is None and len(self._path) > 0:
             # we had better be in a known position!
             if self._loc.index not in self._map:
                raise IndexError("Fell of the edge of the world! Index ({0},{1}) is not in this taxi's map".format(
                      self._loc.index[0], self._loc.index[1]))
             #  if we are resuming from a previous path point, just pop the path
             if self._path[0][0] == self._loc.index[0] and self._path[0][1] == self._loc.index[1]:
                self._path.pop(0)
                # if after that, no more path is left, we're done. No need to drive further.
                if len(self._path) == 0:
                   return
             # we need to be going to a reachable location
             if self._path[0] not in self._map[self._loc.index]:
                raise IndexError("Can't get there from here! Map doesn't have a path to ({0},{1}) from ({2},{3})".format(
                                 self._path[0][0], self._path[0][1], self._loc.index[0], self._loc.index[1]))
             # otherwise look up the next place to go from the map
             nextPose = self._loc.indicate(self._direction,self._map[self._loc.index][self._path[0]][0])
             # update our next locations appropriately. If we're at the destination, or
             # can't move as expected, the next location will be None, meaning we will stop
             # here and will have to plan our path again.
             self._nextLoc = nextPose[0]
             self._nextDirection = nextPose[1]

      # recvMsg handles various dispatcher messages. 
      def recvMsg(self, msg, **args):
          timeOfMsg = self._world.simTime
          # A new fare has requested service: add it to the list of availables
          if msg == self.FARE_ADVICE:
             callTime = self._world.simTime
             self._availableFares[callTime,args['origin'][0],args['origin'][1]] = FareInfo(args['destination'],args['price'])
             return
          # the dispatcher has approved our bid: mark the fare as ours
          elif msg == self.FARE_ALLOC:
             for fare in self._availableFares.items():
                 if fare[0][1] == args['origin'][0] and fare[0][2] == args['origin'][1]:
                    if fare[1].destination[0] == args['destination'][0] and fare[1].destination[1] == args['destination'][1]:
                       fare[1].allocated = True
                       return
          # we just dropped off a fare and received payment, add it to the account
          elif msg == self.FARE_PAY:
             self._account += args['amount']
             return
          # a fare cancelled before being collected, remove it from the list
          elif msg == self.FARE_CANCEL:
             for fare in self._availableFares.items():
                 if fare[0][1] == args['origin'][0] and fare[0][2] == args['origin'][1]: # and fare[1].allocated: 
                    if self._expectedBidding and fare[1].allocated and self._passenger is None:
                       if self._nextLoc is not None and self._nextLoc.admitted(self) >= 0:
                          self._nextLoc.abandon(self._nextDirection, self)
                       self._nextLoc = None
                       self._nextDirection = -1
                       self._entryAttempts = 0
                       self._path = []
                    del self._availableFares[fare[0]]
                    return
      #_____________________________________________________________________________________________________________________

      ''' HERE IS THE PART THAT YOU NEED TO MODIFY
      '''

      # observe clear/blocked transitions once per tick, following lecture 9.
      def _observeTraffic(self):
          if self._lastTrafficObservation == self._world.simTime:
             return
          for location in self._map:
              node = self._world.getNode(location[0], location[1])
              blocked = int(not node.haveSpace or node.occupied >= node.capacity)
              # one clear and one blocked pseudo-observation for each row.
              counts = self._trafficCounts.setdefault(location, [[1, 1], [1, 1]])
              if location in self._trafficState:
                 previous = self._trafficState[location]
                 counts[previous][blocked] += 1
              self._trafficState[location] = blocked
          self._trafficDelay = {}
          self._lastTrafficObservation = self._world.simTime

      # expected blocked ticks before the first clear state, capped at ten ticks.
      def _expectedDelay(self, location):
          if location not in self._trafficDelay:
             counts = self._trafficCounts[location]
             state = self._trafficState[location]
             blocked_next = counts[state][1] / sum(counts[state])
             stays_blocked = counts[1][1] / sum(counts[1])
             delay = 0
             for step in range(10):
                 delay += blocked_next
                 blocked_next *= stays_blocked
             self._trafficDelay[location] = delay
          return self._trafficDelay[location]

      def _stepCost(self, origin, destination):
          distance = self._map[origin][destination][1]
          if not self._trafficPlanning:
             return distance
          start = self._world.getNode(origin[0], origin[1])
          finish = self._world.getNode(destination[0], destination[1])
          estimate = max(0, self._world.travelTime(start, finish))
          base_time = max(distance, estimate + max(0, start.traffic))
          return base_time + self._expectedDelay(destination)

      # uniform cost search, using distance or estimated time plus expected delay.
      def _planPath(self, origin, destination, **args):
          if origin is None:
             return [self._onDutyPos]
          if origin not in self._map or destination not in self._map:
             return []
          if self._trafficPlanning:
             self._observeTraffic()

          frontier = [(0, origin, [origin])]
          best_cost = {origin: 0}

          while frontier:
                cost, current, path = heapq.heappop(frontier)
                # an older queue entry may have a more expensive route.
                if cost > best_cost[current]:
                   continue
                # check the goal before expanding, including dead-end destinations.
                if current == destination:
                   return path

                for neighbour, road in self._map[current].items():
                    if neighbour == args.get('avoid'):
                       continue
                    new_cost = cost + self._stepCost(current, neighbour)
                    if neighbour not in best_cost or new_cost < best_cost[neighbour]:
                       best_cost[neighbour] = new_cost
                       heapq.heappush(frontier, (new_cost, neighbour, path + [neighbour]))
          return []
                
      # TODO
      # this function decides whether to offer a bid for a fare. In general you can consider your current position, time,
      # financial state, the collection and dropoff points, the time the fare called - or indeed any other variable that
      # may seem relevant to decide whether to bid. The (crude) constraint-satisfaction method below is only intended as
      # a hint that maybe some form of CSP solver with automated reasoning might be a good way of implementing this. But
      # other methodologies could work well. For best results you will almost certainly need to use probabilistic reasoning.
      def _bidOnFare(self, time, origin, destination, price):
          if not self._expectedBidding:
             return self._legacyBidOnFare(time, origin, destination, price)
          if not self.onDuty or self._loc is None or self._passenger is not None:
             return False
          if self._path or any(info.allocated for info in self._availableFares.values()):
             return False
          if origin == destination or origin not in self._map or destination not in self._map:
             return False
          pickup = self._planPath(self._loc.index, origin)
          journey = self._planPath(origin, destination)
          if not pickup or not journey:
             return False
          pickup_time = self._routeTime(pickup) + 2
          journey_time = self._routeTime(journey) + 1
          remaining_wait = self._maxFareWait - (self._world.simTime - time)
          if pickup_time >= remaining_wait or self._account <= pickup_time + journey_time:
             return False
          pickup_probability = self._routeReliability(pickup, remaining_wait - pickup_time)
          delivery_probability = self._routeReliability(journey, 10)
          # two outcomes: payment after successful service, or costs without payment.
          expected_return = pickup_probability * (delivery_probability * 0.9 * price - journey_time) - pickup_time
          self._bidEstimates[time, origin, destination] = {
              'expected_pickup_minutes': pickup_time, 'expected_trip_minutes': journey_time,
              'pickup_probability': pickup_probability, 'delivery_probability': delivery_probability,
              'expected_return_gbp': expected_return,
          }
          return expected_return > 0

      def _routeTime(self, path):
          if not self._trafficPlanning:
             return len(path) - 1
          return sum(max(1, self._stepCost(a, b)) for a, b in zip(path, path[1:]))

      def _routeReliability(self, path, slack):
          if not self._trafficPlanning or len(path) < 2:
             return 1
          horizon = min(10, max(1, int(slack)))
          locations = list(path[1:])
          if not self._world.getNode(*path[0]).haveSpace:
             locations.insert(0, path[0])
          probability = 1
          for location in locations:
              counts = self._trafficCounts[location]
              state = self._trafficState[location]
              blocked_next = counts[state][1] / sum(counts[state])
              stays_blocked = counts[1][1] / sum(counts[1])
              probability *= 1 - blocked_next * stays_blocked**(horizon - 1)
          return probability

      # retain the supplied rule for controlled before-and-after experiments.
      def _legacyBidOnFare(self, time, origin, destination, price):
          NoCurrentPassengers = self._passenger is None
          NoAllocatedFares = len([fare for fare in self._availableFares.values() if fare.allocated]) == 0
          TimeToOrigin = self._world.travelTime(self._loc, self._world.getNode(origin[0], origin[1]))
          TimeToDestination = self._world.travelTime(self._world.getNode(origin[0], origin[1]),
                                                     self._world.getNode(destination[0], destination[1]))
          FiniteTimeToOrigin = TimeToOrigin > 0
          FiniteTimeToDestination = TimeToDestination > 0
          CanAffordToDrive = self._account > TimeToOrigin
          FairPriceToDestination = price > TimeToDestination
          PriceBetterThanCost = FairPriceToDestination and FiniteTimeToDestination
          FareExpiryInFuture = self._maxFareWait > self._world.simTime-time
          EnoughTimeToReachFare = self._maxFareWait-self._world.simTime+time > TimeToOrigin
          SufficientDrivingTime = FiniteTimeToOrigin and EnoughTimeToReachFare 
          WillArriveOnTime = FareExpiryInFuture and SufficientDrivingTime
          NotCurrentlyBooked = NoCurrentPassengers and NoAllocatedFares
          CloseEnough = CanAffordToDrive and WillArriveOnTime
          Worthwhile = PriceBetterThanCost and NotCurrentlyBooked 
          Bid = CloseEnough and Worthwhile
          return Bid

      # TODO (optional) improve on the abandon logic. Almost anything could be done here: interrogating the Nodes,
      # replanning the path, waiting, or whatever.
      # inputs: None (the function should probably interrogate the taxi's own _entryAttempts variable to see
      # how many times it has been unsuccessful in entering the node given by _nextLoc)
      # outputs: a Boolean value (True or False) indicating whether the taxi has indeed chosen to abandon the attempt.
      # if it does, it should definitely call the target Node's abandon() method.
      def _abandonNext(self):
          if self._trafficPlanning:
             self._observeTraffic()
             if self._nextLoc is None:
                self._entryAttempts = 0
                return False
             if self._entryAttempts < 5 or self._loc is None or not self._path:
                return False
             destination = self._path[-1]
             detour = self._planPath(self._loc.index, destination, avoid=self._nextLoc.index)
             if not detour:
                return False
             remaining = list(self._path)
             if remaining[0] != self._loc.index:
                remaining.insert(0, self._loc.index)
             current_cost = sum(self._stepCost(a, b) for a, b in zip(remaining, remaining[1:]))
             detour_cost = sum(self._stepCost(a, b) for a, b in zip(detour, detour[1:]))
             if detour_cost + 1 >= current_cost:
                return False
             self._nextLoc.abandon(self._nextDirection, self)
             self._path = detour
             self._entryAttempts = 0
             return True
          # simple fixed threshold for abandoning
          if self._entryAttempts >= 5:
             if self._nextLoc is not None: # make sure we have a Node to abandon!
                self._nextLoc.abandon(self._nextDirection, self)
                return True
             # no Node. Reset the entry counter in preparation for picking a new target Node.
             self._entryAttempts = 0
          return False # keep waiting, or pick a new target if there was none to begin with.



